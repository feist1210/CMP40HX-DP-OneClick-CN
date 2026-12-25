"""仅处理用户自己的 ROM；严格限定已知版本；不写硬件/注册表。"""
import argparse
import hashlib
from pathlib import Path
import sys
import patch_vbios as upstream

# 兼容性指纹（公开上游参考版与实测 ASUS 板卡版）；不分发 ROM。
STOCK_TO_V19 = {
    upstream.EXPECTED_STOCK_SHA256: upstream.EXPECTED_V19_SHA256,
    "da1bf8b337ccf3a45228dd22b2e6576adf3940f598bf2c9acf191c53acfb5981":
        "b295b4acd7bfca82d3da5f86e55f896d4733e609009b1d0aa371d856c5355aec",
}
V19_HASHES = frozenset(STOCK_TO_V19.values())

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def validate(raw):
    require(len(raw) == upstream.EXPECTED_LEN and raw[:2] == b"\x55\xaa",
            "ROM 长度或头部不匹配")
    for name, start, end in upstream.ROM_SEGMENTS:
        require(sum(raw[start:end]) % 256 == 0, name + " 校验失败")

def extract(data):
    if len(data) == upstream.EXPECTED_LEN:
        raw = data
    elif len(data) == 1047040 and data[:4] == b"NVGI":
        raw = data[0x28600:0x28600+upstream.EXPECTED_LEN]
        require(raw == data[0xa1600:0xa1600+upstream.EXPECTED_LEN],
                "NVGI 双副本不一致，停止")
    else:
        raise ValueError("不认识的导出格式，拒绝猜测/截断")
    validate(raw)
    return raw

def prepare(data):
    require(not sys.flags.optimize, "请不要用 python -O 运行")
    raw = extract(data)
    sha0 = sha(raw)
    if sha0 in V19_HASHES:
        return raw
    require(sha0 in STOCK_TO_V19, "未知 ROM SHA256："+sha0+"；不应用补丁")
    result = bytes(upstream.patch_vbios(raw, profile="v19"))
    validate(result)
    require(sha(result) == STOCK_TO_V19[sha0], "V19 输出 SHA256 不符合已知值")
    return result

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    a = ap.parse_args()
    require(not a.output.exists(), "输出已经存在，拒绝覆盖")
    result = prepare(a.input.read_bytes())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("xb") as f:
        f.write(result)
    print("软件覆盖用 V19 SHA256:", sha(result))
    print("仅生成文件，未写注册表、未刷入显卡 ROM。")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        sys.exit("停止："+str(e))
