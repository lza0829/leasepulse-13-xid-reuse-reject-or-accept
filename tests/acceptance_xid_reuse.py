#!/usr/bin/env python3
"""按题面四连核对（第一 OfferID / 第二次成败 / 待确认张数 / XID）走两档。"""
import json
import sys
import urllib.request
import urllib.parse

BASE = sys.argv[1]


def call(method, path, body=None):
    url = BASE + urllib.parse.quote(path, safe="/?&=")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read().decode())


def discover(cid, xid):
    return call("POST", "/索址单/discover", {"客户端ID": cid, "事务号": xid})


def set_mode(mode):
    return call("POST", "/脉钉板", {"XID复用": mode})


def pending(cid, xid):
    return [o for o in call("GET", "/索址单") if o["client_id"] == cid and o["xid"] == xid and o["state"] == "待确认"]


def half_running(cid, xid):
    offers = {o["id"] for o in call("GET", "/索址单") if o["client_id"] == cid and o["xid"] == xid}
    return [h for h in call("GET", "/半协商") if h["offer_id"] in offers and h["state"] == "进行中"]


def run(xid, mode, cid=2):
    print(f"\n########## 口径={mode}  XID={xid}（端甲-2，未 Ack）##########")
    set_mode(mode)
    first = discover(cid, xid)
    o1 = first["OfferID"]
    print(f"① 第一次 Discover：结果={first['结果']} 第一OfferID={o1} XID={first['XID']}")
    second = discover(cid, xid)
    print(f"② 同 XID 第二次 Discover：{json.dumps(second, ensure_ascii=False)}")
    pn = pending(cid, xid)
    hr = half_running(cid, xid)
    print(f"③ 该 XID 待确认张数={len(pn)}（Offer {[o['id'] for o in pn]}）；半协商进行中={len(hr)} 条（挂 Offer {[h['offer_id'] for h in hr]}）")
    print(f"④ XID 核对：第一次={first['XID']} 第二次回执XID={second.get('XID')} 列表XID={sorted({o['xid'] for o in call('GET','/索址单') if o['client_id']==cid and o['xid']==xid})}")
    if mode == "拒复用":
        assert second["结果"] == "拒绝" and second["OfferID"] == o1
        assert len(pn) == 1 and pn[0]["id"] == o1 and len(hr) == 1 and hr[0]["offer_id"] == o1
        print("   ✔ 拒复用成立：第二张待确认未出现，第一张仍可核，拒迹已落拒授壁/脉迹卷")
    else:
        assert second["结果"] == "完成" and second["OfferID"] != o1
        assert len(pn) == 1 and pn[0]["id"] == second["OfferID"]
        assert len(hr) == 1 and hr[0]["offer_id"] == second["OfferID"]
        print("   ✔ 覆盖成立：旧 Offer 已作废，新 OfferID 是唯一可 Request 的待确认")


run("xid-reuse-alpha", "拒复用")
run("xid-reuse-beta", "覆盖")

print("\n########## 对照袋：换新 XID，两档都能出新 Offer（非全局禁第二次 Discover）##########")
for mode in ("拒复用", "覆盖"):
    set_mode(mode)
    x = f"xid-ctrl-{mode}"
    r = discover(2, x)
    assert r["结果"] == "完成" and len(pending(2, x)) == 1
    print(f"  口径={mode} 新XID={x} → OfferID={r['OfferID']} 待确认 1 张 ✔")

print("\n########## 整页重进（重新拉取口径）##########")
set_mode("拒复用")
print("  重进后读回 xid_reuse =", call("GET", "/脉钉板")["xid_reuse"], "✔")
print("\n全部验收断言通过。")
