# pj8AI-Controller-Firmware-Porting

PJ8 示範如何把舊控制器的 C++ 韌體移植到新控制器。Python 比對兩份結構化規格，找出受影響的程式位置，產生可套用的 patch，再分別編譯舊版與候選版本，用模擬匯流排（Bus）觀察實際讀寫行為。兩代控制器與規格均為教學用合成資料。

## 跑一次

需要 Python 3.10+、支援 C++17 的 `c++` 編譯器與 Git。預設流程可離線執行，只用 Python 標準函式庫。

```sh
python3 main.py
python3 -m unittest discover -s tests -v
```

預期顯示 `Verified edits: 5/6` 和 `Manual review: irq.ack`。每次會建立獨立的 `output/run-…/` 目錄。

- `report.md` 列出規格差異、硬體行為的改變、受影響的 C++ 行號和待辦。
- `port.patch` 是經編譯與模擬測試的候選修改。原始的 `firmware/` 留作 V1 基準。
- `trace.json` 保留每個欄位的判定、V1 與 V2 的檢查結果，以及模擬匯流排記錄。

## 從一筆 16 bytes 的 DMA 看移植

1. 打開 `specs/v1.json` 與 `specs/v2.json`。V1 的長度單位是 byte，V2 是 32-bit word。長度暫存器從 `0x10` 移到 `0x20`，控制暫存器從 `0x14` 移到 `0x24`，啟動遮罩從 `0x1` 變為 `0x4`。
2. 在 `firmware/controller.cpp` 找到 `start_dma()`。V1 搬 16 bytes 時，先寫 `[0x10] = 16`，再寫 `[0x14] = 1`。
3. 打開產生的 patch。移植後，同一筆 16 bytes 先寫 `[0x20] = 4`，再寫 `[0x24] = 4`。長度若是 3 bytes，V2 無法用整數個 word 表示，韌體拒絕請求且不寫暫存器。
4. `tests/probe.cpp` 呼叫編譯好的 C++ 驅動並記錄操作。Python 依規格檢查位址、長度、遮罩、呼叫次數與結果。trace 裡的數字是十進位，所以 V2 的第一筆是 `dma 16 1 32 4 36 4`，其中 `1` 表示請求已接受。

## ECC 與中斷

- **ECC 路徑**：V1 在 CPU 執行檢查，V2 改呼叫 Bus 的硬體檢查介面。測試用奇偶校驗模擬資料檢查，驗證兩組資料的結果及硬體介面的呼叫次數。實際 BCH／LDPC 糾錯能力與硬體效能需另行驗證。
- **中斷清除**：模擬器從兩個事件都待處理（`0b11`）開始。V1 透過讀取清除，V2 需寫 1 清指定 bit。舊程式在 V2 讀取後仍為 `0b11`，測試預期清除 bit 0 後剩 `0b10`。報告保留這個失敗，交由工程師確認中斷擁有權與處理順序。

這組範例共有六個差異欄位，其中五個完成自動修改且通過主機端檢查。「5/6」的分母是本範例的差異欄位，實際專案移植率與晶片驗證需另行評估。

## 換規格與選用模型

```sh
python3 main.py --old specs/v1.json --new specs/v2.json --out output
python3 main.py --strict
```

`--old` 應描述現有 C++ 韌體。影響分析會找出已知符號的定義與使用行，規則只在舊版程式片段能唯一定位時修改。新增、刪除或變更的額外欄位會出現在人工待辦。已建模欄位若使用模擬器不支援的值，會直接報錯。

一般模式完成分析時回傳 0，非預期的行為回歸或執行錯誤回傳 1。`--strict` 適合當驗收關卡，仍有人工待辦時回傳 2。

設定環境變數 `OPENAI_API_KEY` 後，可用 OpenAI 為人工待辦產生審查建議：

```sh
python3 -m pip install -r requirements.txt
python3 main.py --model gpt-4.1-mini
```

`advisor.py` 把待辦差異與舊版 `firmware/controller.cpp` 送到 OpenAI Responses API。模型針對每個待辦欄位回傳一項建議，Python 核對欄位後寫入報告。Patch 與模擬驗證仍由原有流程產生。省略 `--model` 即可離線執行。
