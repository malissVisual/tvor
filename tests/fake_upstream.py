from fastapi import FastAPI, Request
app = FastAPI()
SEEN = []
@app.post("/v1/messages")
async def m(request: Request):
    b = await request.json()
    SEEN.append({"model": b["model"], "key": request.headers.get("x-api-key"), "beta": request.headers.get("anthropic-beta"), "q": str(request.url.query)})
    open("/tmp/upstream_seen.json","w").write(__import__("json").dumps(SEEN))
    return {"id":"msg_1","type":"message","role":"assistant","model":b["model"],"content":[{"type":"text","text":"ahoj"}],
            "stop_reason":"end_turn","stop_sequence":None,"usage":{"input_tokens":1000,"output_tokens":200,"cache_read_input_tokens":5000,"cache_creation_input_tokens":0}}
