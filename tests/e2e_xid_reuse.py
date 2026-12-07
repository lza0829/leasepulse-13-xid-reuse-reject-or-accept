#!/usr/bin/env python3
"""XID 复用口径端到端核对：拒复用 / 覆盖 两档 + 拨钮反转 + 对照袋。"""
import json
import sys
import urllib.request
import urllib.error
import urllib.parse

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:13801/api"
CID = 2  # 端甲-2

passed = []
failed = []


def call(method, path, body=None):
    url = BASE + urllib.parse.quote(path, safe="/?&=")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")


def get(path):
    return call("GET", path)[1]


def discover(xid):
    return call("POST", "/索址单/discover", {"客户端ID": CID, "事务号": xid})


def set_reuse(mode):
    return call("POST", "/脉钉板", {"XID复用": mode})


def offers_for(xid, state=None):
    rs = get("/索址单")
    return [o for o in rs if o["xid"] == xid and o["client_id"] == CID and (state is None or o["state"] == state)]


def half_for(xid):
    offers = {o["id"]: o for o in get("/索址单") if o["xid"] == xid}
    return [h for h in get("/半协商") if h["offer_id"] in offers]


print("=== 0. 默认口径与非法值校验 ===")
pol = get("/脉钉板")
check("默认口径=拒复用（种子不带，由产品新放）", pol["xid_reuse"] == "拒复用", str(pol.get("xid_reuse")))
code, bad = set_reuse("瞎写")
check("非法口径被 400 拒绝", code == 400, str(bad))

print("\n=== A. 拒复用档：xid-reuse-alpha 两次 Discover ===")
s1, r1 = discover("xid-reuse-alpha")
o1 = r1.get("OfferID")
check("A1 首次 Discover 成功出 Offer", s1 == 200 and r1["结果"] == "完成" and o1, str(r1))
check("A1 记录第一 OfferID 与 XID", r1.get("XID") == "xid-reuse-alpha", f"OfferID={o1} XID={r1.get('XID')}")

s2, r2 = discover("xid-reuse-alpha")
check("A2 同 XID 第二次 Discover 被明确拒绝", s2 == 200 and r2["结果"] == "拒绝", str(r2))
check("A2 拒绝回执仍指回第一张 OfferID", r2.get("OfferID") == o1, str(r2))

pending_a = offers_for("xid-reuse-alpha", "待确认")
check("A3 同 XID 待确认只有第一张（无第二张并行 Offer）",
      len(pending_a) == 1 and pending_a[0]["id"] == o1, str([(o["id"], o["state"]) for o in pending_a]))

half_a = half_for("xid-reuse-alpha")
running_a = [h for h in half_a if h["state"] == "进行中"]
check("A4 半协商同 XID 仅一条进行中且挂第一张 Offer",
      len(running_a) == 1 and running_a[0]["offer_id"] == o1, str([(h["id"], h["offer_id"], h["state"]) for h in half_a]))

naks = get("/拒授壁")
check("A5 拒授壁留有 XID 复用拒绝迹", any("XID复用拒绝" in n["reason"] and "xid-reuse-alpha" in n["reason"] for n in naks))
events = get("/脉迹卷")
check("A5 脉迹卷留有复用拒绝迹", any(e["kind"] == "拒授" and "XID复用拒绝" in e["detail"] and "xid-reuse-alpha" in e["detail"] for e in events))

print("\n=== A-对照袋：新 XID 在拒复用档下照常出 Offer（不是全局禁第二次 Discover）===")
s3, r3 = discover("xid-fresh-control-1")
check("C1 新 XID Discover 成功", s3 == 200 and r3["结果"] == "完成" and r3["OfferID"] != o1, str(r3))
check("C1 新 XID 各有一张待确认", len(offers_for("xid-fresh-control-1", "待确认")) == 1)
check("C1 第一张 alpha Offer 仍待确认可核", len(offers_for("xid-reuse-alpha", "待确认")) == 1)

print("\n=== A-跨客户端隔离：同 XID 不同客户端不算复用 ===")
s4, r4 = call("POST", "/索址单/discover", {"客户端ID": 3, "事务号": "xid-reuse-alpha"})
check("X1 别的客户端用同 XID 可独立出 Offer", s4 == 200 and r4["结果"] == "完成", str(r4))

print("\n=== B. 拨钮到覆盖档：xid-reuse-beta 两次 Discover，结果必须反过来 ===")
code, p = set_reuse("覆盖")
check("B0 口径已拨成覆盖", code == 200 and p["xid_reuse"] == "覆盖", str(p.get("xid_reuse")))
check("B0 整页重进（重新 GET）口径仍在", get("/脉钉板")["xid_reuse"] == "覆盖")

s5, r5 = discover("xid-reuse-beta")
ob1 = r5.get("OfferID")
check("B1 覆盖档首次 Discover 成功", s5 == 200 and r5["结果"] == "完成" and ob1, str(r5))
s6, r6 = discover("xid-reuse-beta")
ob2 = r6.get("OfferID")
check("B2 同 XID 第二次 Discover 成功（与拒复用相反）", s6 == 200 and r6["结果"] == "完成" and ob2 and ob2 != ob1, str(r6))

pending_b = offers_for("xid-reuse-beta", "待确认")
check("B3 同 XID 只剩新 Offer 一张待确认", len(pending_b) == 1 and pending_b[0]["id"] == ob2,
      str([(o["id"], o["state"]) for o in offers_for("xid-reuse-beta")]))
old_b = offers_for("xid-reuse-beta", "作废")
check("B3 旧 Offer 已作废", len(old_b) == 1 and old_b[0]["id"] == ob1, str([(o["id"], o["state"]) for o in old_b]))

half_b = half_for("xid-reuse-beta")
run_b = [h for h in half_b if h["state"] == "进行中"]
sup_b = [h for h in half_b if h["state"] == "已取代"]
check("B4 新半协商唯一进行中且挂新 Offer", len(run_b) == 1 and run_b[0]["offer_id"] == ob2,
      str([(h["offer_id"], h["state"]) for h in half_b]))
check("B4 旧半协商标已取代且挂旧 Offer", len(sup_b) == 1 and sup_b[0]["offer_id"] == ob1)
events = get("/脉迹卷")
check("B5 脉迹卷留有覆盖迹", any("同XID覆盖" in e["detail"] and "xid-reuse-beta" in e["detail"] for e in events))
naks = get("/拒授壁")
check("B5 覆盖档不误写拒授壁", not any("xid-reuse-beta" in n["reason"] for n in naks))

print("\n=== B-对照袋：覆盖档下新 XID 同样能出新 Offer ===")
s7, r7 = discover("xid-fresh-control-2")
check("C2 新 XID Discover 成功", s7 == 200 and r7["结果"] == "完成", str(r7))
check("C2 新 XID 待确认一张", len(offers_for("xid-fresh-control-2", "待确认")) == 1)

print("\n=== C. 钮再拨回拒复用：beta 第三次 Discover 必须又变回拒绝 ===")
code, p = set_reuse("拒复用")
check("C0 口径拨回拒复用", code == 200 and p["xid_reuse"] == "拒复用")
s8, r8 = discover("xid-reuse-beta")
check("C1 beta 再 Discover 被拒绝（钮拨结果即反转）", s8 == 200 and r8["结果"] == "拒绝" and r8.get("OfferID") == ob2, str(r8))
check("C1 覆盖档留下的新 Offer 仍是唯一待确认",
      [(o["id"], o["state"]) for o in offers_for("xid-reuse-beta", "待确认")] == [(ob2, "待确认")]
      and [(o["id"], o["state"]) for o in offers_for("xid-reuse-beta", "作废")] == [(ob1, "作废")])
s9, r9 = discover("xid-reuse-gamma")
check("C2 全新 XID 不受影响仍可出 Offer", s9 == 200 and r9["结果"] == "完成", str(r9))

print("\n=== D. 待确认总账：各 XID 不串账 ===")
all_offers = get("/索址单")
for xid in ("xid-reuse-alpha", "xid-reuse-beta"):
    pn = [o for o in all_offers if o["xid"] == xid and o["client_id"] == CID and o["state"] == "待确认"]
    check(f"D 同 XID({xid}) 待确认恒为 1 张", len(pn) == 1, str([(o["id"], o["state"]) for o in pn]))

print(f"\n==== 汇总：{len(passed)} PASS / {len(failed)} FAIL ====")
if failed:
    print("失败项：")
    for f in failed:
        print(" -", f)
    sys.exit(1)
print("全部通过")
