#!/usr/bin/env python3
"""
快递取件码同步服务器
运行在 Mac 上，Apple Watch 通过网络连接此服务器来拉取快递信息

启动方式: python3 server/main.py
依赖安装: pip3 install fastapi uvicorn requests
"""

import json
import hashlib
import time
import requests
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
import uvicorn

app = FastAPI(title="取件码同步服务器")

# ========================================
# 🔐 硬编码 API Key（两端一致，用户无感）
# ========================================
FIXED_API_KEY = "pickup2026"
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)

async def require_api_key(api_key: Optional[str] = Depends(API_KEY_HEADER)):
    """校验 API Key（简单固定密钥，防路人扫描）"""
    if not api_key or api_key != FIXED_API_KEY:
        raise HTTPException(status_code=403, detail="拒绝访问")

# ========================================
# 配置 - 修改这里!!!
# ========================================
# 快递100 API 密钥（免费注册: https://api.kuaidi100.com/）
KUAIDI100_CUSTOMER = ""  # 填你的 customer ID
KUAIDI100_KEY = ""       # 填你的 API Key

# 服务器端口
PORT = 8888

# ========================================
# 快递公司编码对照表
# ========================================
COURIER_MAP = {
    "shunfeng": "顺丰",
    "yuantong": "圆通",
    "zhongtong": "中通",
    "yunda": "韵达",
    "jtexpress": "极兔",
    "ems": "邮政",
    "shentong": "申通",
    "jd": "京东",
    "debangwuliu": "德邦",
    "cainiao": "菜鸟",
    "danniao": "丹鸟",
}


def query_kuaidi100(tracking_number: str, phone: str = "") -> dict:
    """通过快递100 API查询单号"""
    if not KUAIDI100_CUSTOMER or not KUAIDI100_KEY:
        return {"success": False, "error": "API密钥未配置"}

    param = json.dumps({
        "com": "auto",
        "num": tracking_number,
        "phone": phone,
        "resultv2": "1",
    })

    sign_str = param + KUAIDI100_KEY + KUAIDI100_CUSTOMER
    sign = hashlib.md5(sign_str.encode()).hexdigest().upper()

    try:
        resp = requests.post(
            "https://poll.kuaidi100.com/poll/query.do",
            data={
                "customer": KUAIDI100_CUSTOMER,
                "sign": sign,
                "param": param,
            },
            timeout=15,
        )
        data = resp.json()
        return {"success": True, "data": data}
    except Exception as e:
        return {"success": False, "error": str(e)}


def extract_pickup_code(tracking_info: dict) -> Optional[dict]:
    """从物流轨迹中提取取件码"""
    import re

    data = tracking_info.get("data", [])
    if isinstance(data, dict):
        data = data.get("data", [])

    all_text = ""
    for item in data:
        if isinstance(item, dict):
            context = item.get("context", "")
            all_text += context + " "

    # 匹配各种取件码格式
    patterns = [
        r"取件码[：:\s]*([A-Za-z0-9]{4,8})",
        r"取货码[：:\s]*([A-Za-z0-9]{4,8})",
        r"提货码[：:\s]*([A-Za-z0-9]{4,8})",
        r"验证码[：:\s]*([0-9]{4,8})",
        r"码[：:\s]*([0-9]{4,8})",
        r"([0-9]{6,8})[号柜柜]",
    ]

    for pattern in patterns:
        match = re.search(pattern, all_text, re.IGNORECASE)
        if match:
            return {"code": match.group(1), "found": True}

    return None


def parse_location(tracking_info: dict) -> str:
    """从轨迹中提取取件位置"""
    data = tracking_info.get("data", [])
    if isinstance(data, dict):
        data = data.get("data", [])

    location_keywords = ["丰巢", "菜鸟驿站", "快递柜", "驿站", "自提柜", "门卫", "前台"]
    for item in data:
        if isinstance(item, dict):
            context = item.get("context", "")
            for kw in location_keywords:
                if kw in context:
                    return context.strip()
    return "请查看物流详情"


def get_courier_name(com_code: str) -> str:
    """转换快递公司编码为中文名"""
    return COURIER_MAP.get(com_code, com_code)


# ========================================
# 模拟数据（没配API密钥时使用）
# ========================================
MOCK_DELIVERIES = [
    {"code": "5678", "courier": "顺丰", "location": "小区南门丰巢柜"},
    {"code": "1234", "courier": "菜鸟", "location": "菜鸟驿站7号楼"},
    {"code": "9999", "courier": "京东", "location": "公司前台快递架"},
]


# ========================================
# API 路由
# ========================================

@app.get("/ping")
def ping(_: str = Depends(require_api_key)):
    """健康检查 - Watch 用来检测服务器是否在线"""
    return {"status": "ok", "time": time.time()}


@app.post("/sync")
async def sync_deliveries(request: Request, _: str = Depends(require_api_key)):
    """
    同步快递信息
    Watch 发来手机号，服务器查询并返回取件码列表

    如果配了快递100 API密钥，会尝试查询；
    否则返回模拟数据（用于测试）
    """
    try:
        body = await request.json()
        phone = body.get("phone", "").strip()
    except Exception:
        return JSONResponse({"codes": [], "message": "请求格式错误"}, status_code=400)

    if not phone:
        return JSONResponse({"codes": [], "message": "请输入手机号"}, status_code=400)

    codes = []
    message = ""

    if KUAIDI100_CUSTOMER and KUAIDI100_KEY:
        # 真实查询模式
        # 注意：快递100的手机号反查需要企业认证
        # 个人用户只能手动输入运单号查询
        message = "已配置API - 请通过运单号查询"
    else:
        # 模拟模式 - 返回示例数据
        codes = MOCK_DELIVERIES
        message = "模拟数据"

    return JSONResponse({
        "codes": codes,
        "message": message,
        "phone": phone,
        "timestamp": time.time(),
    }, status_code=200)


@app.post("/track")
async def track_package(request: Request, _: str = Depends(require_api_key)):
    """
    根据运单号查询单个快递
    Body: {"tracking_number": "SF1234567890", "phone": "138xxxx"}
    """
    try:
        body = await request.json()
        tn = body.get("tracking_number", "").strip()
        phone = body.get("phone", "").strip()
    except Exception:
        return JSONResponse({"error": "请求格式错误"}, status_code=400)

    if not tn:
        return JSONResponse({"error": "请输入运单号"}, status_code=400)

    if not KUAIDI100_CUSTOMER or not KUAIDI100_KEY:
        return JSONResponse({
            "error": "API未配置",
            "hint": "请到 https://api.kuaidi100.com/ 注册获取免费API密钥"
        }, status_code=400)

    result = query_kuaidi100(tn, phone)
    if not result["success"]:
        return JSONResponse({"error": result.get("error", "查询失败")}, status_code=500)

    data = result["data"]
    pickup = extract_pickup_code(data)
    courier = get_courier_name(data.get("com", ""))

    return JSONResponse({
        "tracking_number": tn,
        "courier": courier,
        "state": data.get("state", ""),
        "pickup_code": pickup,
        "location": parse_location(data) if pickup else "",
        "traces": data.get("data", [])[-5:],  # 最近5条轨迹
    }, status_code=200)


@app.get("/info")
def server_info(_: str = Depends(require_api_key)):
    """返回服务器配置信息"""
    return {
        "version": "1.0",
        "api_configured": bool(KUAIDI100_CUSTOMER and KUAIDI100_KEY),
        "port": PORT,
    }


# ========================================
# 启动
# ========================================
def get_local_ip() -> str:
    """获取本机局域网IP"""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    finally:
        s.close()
    return ip


if __name__ == "__main__":
    local_ip = get_local_ip()

    print("=" * 45)
    print("  取件码同步服务器")
    print("=" * 45)
    print(f"  本机IP:  {local_ip}")
    print(f"  端口:    {PORT}")
    print(f"  状态:    {'真实API' if KUAIDI100_CUSTOMER else '模拟模式'}")
    print()
    print("  按 Ctrl+C 停止")
    print("=" * 45)

    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
