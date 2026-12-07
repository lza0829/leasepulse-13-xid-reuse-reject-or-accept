#!/usr/bin/env python3
"""服务层边界：覆盖档池耗尽/冲突无空闲时，不得先作废旧 Offer。"""
import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="lpunit-")
os.environ["LEASEPULSE_DB"] = os.path.join(_tmp, "unit.db")
sys.path.insert(0, "/workspace/backend")

from app.seed import seed_if_empty  # noqa: E402
from app.services import lease as svc  # noqa: E402
from app.db import db  # noqa: E402

seed_if_empty()

CID = 2  # 端甲-2，甲段池 10..40，.10 已被种子租约占用，剩 30 个空闲

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")


# 用 30 个不同 XID 把甲段打满
fill_xids = [f"xid-fill-{i}" for i in range(30)]
for x in fill_xids:
    r = svc.discover(CID, x)
    assert r["结果"] == "完成", r
full = svc.discover(CID, "xid-pool-full-probe")
check("池已耗尽探测", full["结果"] == "拒授" and full["说明"] == "池耗尽", str(full))

# 拨覆盖档，对其中一个已待确认 XID 再 Discover：无新 IP，旧 Offer 必须原样保留
svc.set_policy({"xid_reuse": "覆盖"})
target_xid = fill_xids[0]
with db() as conn:
    before = conn.execute("SELECT id, state FROM offers WHERE xid=? AND client_id=2", (target_xid,)).fetchone()
    before_half = conn.execute(
        "SELECT h.id, h.state FROM half_nego h JOIN offers o ON h.offer_id=o.id WHERE o.xid=?",
        (target_xid,),
    ).fetchone()
r = svc.discover(CID, target_xid)
check("覆盖档池耗尽：第二次 Discover 拒授且不谎称成功", r["结果"] == "拒授" and r["说明"] == "池耗尽", str(r))
with db() as conn:
    after = conn.execute("SELECT id, state FROM offers WHERE xid=? AND client_id=2", (target_xid,)).fetchone()
    after_half = conn.execute(
        "SELECT h.id, h.state FROM half_nego h JOIN offers o ON h.offer_id=o.id WHERE o.xid=?",
        (target_xid,),
    ).fetchone()
check("旧 Offer 仍是待确认、未被作废", dict(after)["state"] == "待确认" and after["id"] == before["id"], str(dict(after)))
check("旧半协商仍进行中、未被取代", dict(after_half)["state"] == "进行中" and after_half["id"] == before_half["id"], str(dict(after_half)))
pending_cnt = len([o for o in svc.list_offers() if o["state"] == "待确认" and o["client_id"] == CID])
check("待确认总数仍是 30，没有丢 Offer 也没有多 Offer", pending_cnt == 30, str(pending_cnt))

# 腾出一个位置（放弃一张），覆盖重 Discover 应成功并取代旧 Offer
free_victim = fill_xids[-1]
with db() as conn:
    hid = conn.execute(
        "SELECT h.id FROM half_nego h JOIN offers o ON h.offer_id=o.id WHERE o.xid=? AND h.state='进行中'",
        (free_victim,),
    ).fetchone()["id"]
svc.abandon_half(hid)
r = svc.discover(CID, target_xid)
check("有空闲后覆盖重 Discover 成功", r["结果"] == "完成" and r["OfferID"] != before["id"], str(r))
with db() as conn:
    states = [(o["id"], o["state"]) for o in conn.execute(
        "SELECT id, state FROM offers WHERE xid=? AND client_id=2 ORDER BY id", (target_xid,))]
check("同 XID 旧作废、新待确认，仅一张待确认", states == [(before["id"], "作废"), (r["OfferID"], "待确认")], str(states))

# 拒复用档非法值
try:
    svc.set_policy({"xid_reuse": "乱来"})
    check("非法口径 ValueError", False)
except ValueError:
    check("非法口径 ValueError", True)

print(f"\n==== 边界测试：{len(passed)} PASS / {len(failed)} FAIL ====")
sys.exit(1 if failed else 0)
