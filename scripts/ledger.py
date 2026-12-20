#!/usr/bin/env python3
"""本地发布记录。只记人工核实的结果，不联网、不上传，也不代替用户授权。"""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

LABEL = {
    "submitting": "已登记发布意图，尚未确认提交",
    "unknown": "结果不明，须查后台",
    "submitted": "有明确提交回执",
    "scheduled": "已定时",
    "reviewing": "审核中",
    "live": "已公开发布",
    "rejected": "审核未通过",
    "failed": "失败且确认未提交",
    "cancelled": "取消且确认未提交",
}
CONFIRMED = {"submitted", "scheduled", "reviewing", "live", "rejected"}
PENDING = {"submitting", "unknown", "scheduled", "reviewing"}


class StoreOnce(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} 只能指定一次")
        setattr(namespace, self.dest, values)


def check_choices(p, a):
    if a.action != "start":
        if any(v is not None for v in (a.timing, a.at, a.final_click)):
            p.error("--timing、--at 和 --final-click 仅用于 start")
        return
    if not a.timing or not a.final_click:
        p.error("start 须确认 --timing now|scheduled 和 --final-click agent|publisher")
    if a.final_click == "publisher":
        p.error("由发布者本人完成最后点击，Agent 不得登记 start 或提交")
    if a.timing == "now" and a.at is not None:
        p.error("立即发布不能指定 --at")
    if a.timing == "scheduled":
        try:
            if not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}([.,][0-9]+)?)?"
                r"(Z|[+-][0-9]{2}:?[0-5][0-9])", a.at or ""
            ):
                raise ValueError
            a.deadline = datetime.fromisoformat(a.at.replace("Z", "+00:00"))
        except ValueError:
            p.error("定时发布须用 --at 指定含时区偏移的 ISO 8601 时间，如 YYYY-MM-DDTHH:MM+08:00")
        if a.deadline <= datetime.now(timezone.utc):
            p.error("--at 须为未来时间")
    choice = f"timing={a.timing} final-click={a.final_click}"
    if a.at:
        choice += f" at={a.at}"
    a.evidence = f"[{choice}] {a.evidence}".rstrip()


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["status", "start", "record"])
    p.add_argument("--log", type=Path, required=True, help="本地 SQLite 数据库路径")
    p.add_argument("--platform", choices=["douyin", "xhs", "channels", "wechat_mp"], required=True)
    p.add_argument("--account", required=True, help="稳定的账号标识，请始终使用同一值")
    p.add_argument("--video", type=Path, required=True, help="实际待发布文件")
    p.add_argument("--state", choices=sorted(set(LABEL) - {"submitting"}),
                   help="failed、cancelled 仅限有证据确认未提交的情况")
    p.add_argument("--evidence", default="", help="核验依据或另发授权，勿写入密钥、Cookie 等")
    p.add_argument("--url", default="", help="核实过的作品或后台链接")
    p.add_argument("--repost", action=StoreOnce, help="填本次明确重发指示，自动登记为另发，仍检查在途状态")
    p.add_argument("--new-edition", action="store_true", help="用户明确授权另发，须附依据")
    p.add_argument("--timing", choices=["now", "scheduled"], action=StoreOnce,
                   help="start 必填，按发布者选择立即发布或定时发布")
    p.add_argument("--at", action=StoreOnce, help="仅定时发布必填，含时区偏移的未来 ISO 8601 时间")
    p.add_argument("--final-click", choices=["agent", "publisher"], action=StoreOnce,
                   help="start 必填，发布者本人点击时禁止 Agent 登记提交")
    a = p.parse_args()
    a.account = unicodedata.normalize("NFC", a.account.strip())
    a.evidence, a.url = a.evidence.strip(), a.url.strip()
    if not a.account:
        p.error("账号不能为空")
    if a.action == "record" and not (a.state and a.evidence):
        p.error("record 必须提供 --state 和非空 --evidence")
    if a.action != "record" and (a.state or a.url):
        p.error("--state 与 --url 仅用于 record")
    if a.repost is not None:
        if a.action != "start" or not a.repost.strip():
            p.error("--repost 用于 start，须有明确的重发指示")
        a.new_edition = True
        a.evidence = ("重发依据：" + a.repost.strip() + " " + a.evidence).strip()
    if a.new_edition and (a.action != "start" or not a.evidence):
        p.error("另发须使用 start --new-edition --evidence 并注明用户授权")
    if a.action == "status" and a.evidence:
        p.error("status 不写入证据")
    check_choices(p, a)
    return a


def fingerprint(path):
    if not path.is_file():
        raise ValueError("视频路径必须是现有文件")
    digest = hashlib.sha256()
    with path.open("rb") as f:
        before = os.fstat(f.fileno())
        if not before.st_size:
            raise ValueError("视频文件为空")
        for data in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(data)
        after = path.stat()
        if not os.path.samestat(before, after) or (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            raise ValueError("读取过程中视频发生变化，请重新核对文件")
    return digest.hexdigest()


def refusal(a, old, seen):
    if a.action == "start":
        if old in PENDING:
            return "须先查后台并记录确定结果，再考虑另发"
        if seen and not a.new_edition:
            return "已有提交记录，禁止重复发布。核实明确重发授权后可用 --repost"
    elif old in CONFIRMED:
        if a.state in {"failed", "cancelled", "unknown"}:
            return "已有提交证据，不能改记为未提交或结果不明"
        if old in {"live", "rejected"} and a.state in {"submitted", "scheduled", "reviewing"}:
            return "不能把已有审核结果退回到提交或审核阶段"
        if old == "scheduled" and a.state == "submitted":
            return "不能用提交回执解除已定时的限制"
        if old == "reviewing" and a.state == "submitted":
            return "不能用提交回执解除审核中的限制"
    return ""


def ledger(db, a, key):
    db.row_factory = sqlite3.Row
    if a.action != "status":
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, utc TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            platform TEXT, account TEXT, sha256 TEXT, attempt INTEGER, action TEXT,
            state TEXT, evidence TEXT, url TEXT, refusal TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_video ON events(platform,account,sha256,id)")
    rows = db.execute("""SELECT * FROM events WHERE platform=? AND account=? AND sha256=?
                         ORDER BY id""", key).fetchall()
    history = [r for r in rows if not r["refusal"]]
    old = history[-1]["state"] if history else None
    if a.action == "status":
        if not old:
            return 4, "本地无记录，无法据此判断是否已发。"
        for r in rows:
            result = "已拦截 " + r["refusal"] if r["refusal"] else LABEL[r["state"]]
            print(r["utc"], f"第{r['attempt']}次", r["action"], r["state"], result, r["evidence"], r["url"])
        return 0, f"当前本地记录 {old}（{LABEL[old]}）"
    why = refusal(a, old, any(r["state"] in CONFIRMED for r in history))
    attempt = history[-1]["attempt"] if history else 1
    if old and not why and a.action == "start":
        attempt += 1
    state = a.state or "submitting"
    # 大文件校验和等待写锁期间可能已过定时时间。
    if a.timing == "scheduled" and a.deadline <= datetime.now(timezone.utc):
        raise ValueError("已过定时时间，请重新确认 --at")
    db.execute("""INSERT INTO events (platform,account,sha256,attempt,action,state,evidence,url,refusal)
                  VALUES (?,?,?,?,?,?,?,?,?)""",
               (*key, attempt, "new-edition" if a.new_edition else a.action, state, a.evidence, a.url, why))
    db.commit()
    if why:
        return 3, f"已拦截，当前仍为 {old}。{why}"
    return 0, f"第{attempt}次，本地已记为 {state}（{LABEL[state]}）"


def main():
    a = arguments()
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0,str(_Path(__file__).resolve().parent))
    from ll_av_gate import require_output
    if a.action=='start':require_output(a.video.resolve(strict=True),stage='publish')
    os.umask(0o077)
    key = (a.platform, a.account, fingerprint(a.video))
    print("平台、账号、视频 SHA-256", *key)
    if a.action == "status":
        try:
            a.log.stat()
        except FileNotFoundError:
            return 4, "本地日志不存在，无法据此判断是否已发。"
        db = sqlite3.connect(a.log.resolve().as_uri() + "?mode=ro", uri=True, timeout=20)
    else:
        a.log.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(a.log, timeout=20)
    try:
        return ledger(db, a, key)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        code, message = main()
    except (OSError, ValueError, sqlite3.Error) as exc:
        code, message = 1, f"无法核实或保存记录，请核对后台和历史回执，本地日志可选。{exc}"
    print(message, file=sys.stderr if code else sys.stdout)
    sys.exit(code)
