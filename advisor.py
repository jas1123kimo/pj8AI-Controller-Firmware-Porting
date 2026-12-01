"""Optional local Ollama reviewer for open porting tasks."""

import json
from urllib.request import Request, urlopen


def advise(model, pending, source):
    if not pending:
        return {}
    task_fields = {item["field"] for item in pending}
    prompt = ("請依附上的舊 C++ 與規格差異，為每個待辦欄位建議一個工程師可驗證的步驟。"
              "以 JSON 物件回答。鍵必須是輸入的 field，值為繁體中文的簡短字串。"
              "這些是尚未驗證的建議。\n"
              + json.dumps(pending, ensure_ascii=False) + "\n" + source)
    payload = {"model": model, "prompt": prompt, "stream": False, "format": "json"}
    request = Request("http://127.0.0.1:11434/api/generate",
                      data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=90) as response:
        outer = json.load(response)
    notes = json.loads(outer["response"])
    if (not isinstance(notes, dict) or set(notes) != task_fields
            or not all(isinstance(note, str) and note.strip() for note in notes.values())):
        raise ValueError("model returned notes that do not match the pending fields")
    return notes
