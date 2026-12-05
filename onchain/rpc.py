import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.request import Request, urlopen

PUBLIC_RPC = "https://ethereum-rpc.publicnode.com"
ARCHIVE_RPC = "https://rpc.mevblocker.io"
CURVE = "0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7"


def erc20_symbol(data):
    raw = b"".join(value.to_bytes(32, "big") for value in data)
    if len(data) == 1:
        return raw.rstrip(b"\0").decode()
    start = data[0]
    end = start + 32 + data[start // 32]
    return raw[start+32:end].decode()


class RpcError(Exception):
    def __init__(self, error):
        self.error = error
        super().__init__(str(error))


def load_json(url, payload=None):
    request = Request(url, headers={"User-Agent": "amm-course-project/1.0"})
    if payload is not None:
        request.data = json.dumps(payload).encode()
        request.add_header("Content-Type", "application/json")
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def _request(method, params, i):
    return {"jsonrpc": "2.0", "method": method, "params": params, "id": i}


def _result(response):
    if "error" in response:
        raise RpcError(response["error"])
    return response["result"]


class Rpc:
    def __init__(self, url, batch_size=20, workers=4):
        self.url = url
        self.batch_size = batch_size
        self.workers = workers

    def call(self, method, params):
        return _result(load_json(self.url, _request(method, params, 0)))

    def batch(self, calls):
        def chunk(group):
            responses = load_json(self.url, [_request(*call, i) for i, call in enumerate(group)])
            if isinstance(responses, dict):
                raise RpcError(responses["error"])
            return [_result(item) for item in sorted(responses, key=lambda item: item["id"])]

        groups = [calls[i:i+self.batch_size] for i in range(0, len(calls), self.batch_size)]
        with ThreadPoolExecutor(max_workers=self.workers) as workers:
            return [item for group in workers.map(chunk, groups) for item in group]


def word(value):
    if isinstance(value, str):
        return value.removeprefix("0x").lower().zfill(64)
    return format(value % (1 << 256), "064x")


def words(data):
    return [int(data[i:i+64], 16) for i in range(2, len(data), 64)]


def address(value):
    return f"0x{value:040x}"


def array_at(data, head):
    offset = data[head] // 32
    return data[offset+1:offset+1+data[offset]]


def calldata(selector, *args):
    return "0x" + selector + "".join(map(word, args))


def eth_call(target, selector, block, *args):
    return "eth_call", [{"to": target, "data": calldata(selector, *args)}, block]


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace("+00:00", "Z")
