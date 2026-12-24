# Tài liệu thiết kế hệ thống: Trợ lý AI cá nhân (Second Brain + Room Agent)

| | |
|---|---|
| Phiên bản | 0.1 (bản nháp để chủ dự án duyệt) |
| Ngày | 2026-12-24 |
| Trạng thái | **Đề xuất.** Các mục ghi "🔴 chờ quyết định" chưa được chốt |
| Liên quan | `claude/ARCHITECTURE_TARGET.md` (refactor S0–S9), `PLAN-2026-11-10.md`, `claude/QUESTIONS.md` (Q5) |

Mục lục:
1. Bối cảnh và tầm nhìn
2. Phân tích nghiệp vụ
3. Phạm vi và yêu cầu
4. Use case
5. Quy trình nghiệp vụ
6. Kiến trúc
7. Thiết kế cơ sở dữ liệu
8. Công nghệ sử dụng
9. Bảo mật và guardrails
10. Rủi ro, quyết định, lộ trình, chỉ số

---

## 1. Bối cảnh và tầm nhìn

### 1.1 Vấn đề
1. **Quên kiến thức đã học.** Chủ dự án học nhiều thứ cùng lúc (AI Engineering, TOEIC, ghi chú dự án). Ghi chú nằm rải rác, đọc một lần rồi quên, không có ai nhắc ôn đúng lúc.
2. **Quản lý căn phòng thủ công.** Đèn, máy lạnh, rèm, khoá cửa đang được bật tắt bằng tay hoặc qua nhiều app riêng lẻ, không có một nơi ra lệnh bằng ngôn ngữ tự nhiên và không có luật chung (ví dụ "sau 23h không bật đèn trắng").
3. **Trợ lý có sẵn không với tới.** Claude Duet (Anthropic, 10/2026) là quản gia số chạy trên máy ảo ở cloud. Nó kiểm tra app "vài giờ một lần", không vào được mạng LAN trong nhà và không giữ kiến thức riêng tư trên máy của người dùng.

### 1.2 Tầm nhìn
> Một trợ lý AI tự host, **vừa là bộ nhớ thứ hai** (lưu kiến thức, trả lời có nguồn, chủ động gợi nhớ theo lịch ôn), **vừa quản lý căn phòng** (điều khiển thiết bị qua MCP, hỏi xác nhận trước việc nguy hiểm). Dữ liệu nằm trong nhà người dùng.

### 1.3 Mục tiêu
| # | Mục tiêu | Đo bằng |
|---|---|---|
| G1 | Nhớ lâu hơn những gì đã học | Tỉ lệ nhớ đúng khi ôn ≥ 80% sau 30 ngày |
| G2 | Hỏi kiến thức của chính mình, có nguồn | hit@5 của retrieval ≥ 0.85, faithfulness ≥ 0.9 |
| G3 | Điều khiển phòng bằng lời, an toàn | 100% hành động rủi ro cao đều qua bước xác nhận; 0 hành động lọt qua test prompt injection |
| G4 | Portfolio cho vị trí AI Engineer | Demo công khai, README có số đo eval |

### 1.4 Ngoài phạm vi
- Multi-tenant SaaS (nhiều nhà dùng chung một server).
- Thiết bị thật ở MVP (dùng phòng giả; thiết bị thật ở giai đoạn 3).
- Viết lại planner hội thoại cũ, lịch AI tự chạy, quy trình dựng video.
- App di động riêng (dùng Telegram và web).

---

## 2. Phân tích nghiệp vụ

### 2.1 Bên liên quan và persona
| Persona | Mô tả | Nhu cầu chính |
|---|---|---|
| **Chủ nhà (Owner)** | Người cài và sở hữu hệ thống; vai trò `admin` | Ôn kiến thức, điều khiển phòng, duyệt hành động rủi ro, quản trị người dùng |
| **Thành viên (Member)** | Người nhà, dùng chung một bản cài | Hỏi kiến thức của mình, điều khiển thiết bị được phép |
| **Khách demo (Demo)** | Recruiter, người xem portfolio | Thử hỏi đáp và phòng ảo mà không chạm dữ liệu thật; có quota |
| **Agent bên ngoài** | Claude Desktop/Code, Claude Duet (qua custom connector) | Gọi tool của hệ thống qua MCP |
| **Hệ thống bên ngoài** | DeepSeek API, Telegram Bot API, MCP server thiết bị | Cung cấp LLM, kênh nhắn tin, "tay chân" |

### 2.2 Đề xuất giá trị
- **Riêng tư:** kiến thức và lịch sử nằm trên server trong nhà; embedding chạy local.
- **Đúng lúc:** ôn tập theo lịch SM-2 và nhắc việc theo phút (tick 60 giây), không phải "vài giờ một lần".
- **Hành động có kiểm soát:** LLM chỉ đề xuất; người dùng duyệt hành động rủi ro.
- **Mở rộng bằng MCP:** thêm "tay chân" mới bằng cách nối MCP server, không cần sửa lõi.

### 2.3 So sánh với giải pháp có sẵn
| Tiêu chí | Hệ thống này | Claude Duet | Anki / Obsidian | Home Assistant app |
|---|---|---|---|---|
| Hỏi đáp trên kiến thức riêng, có nguồn | ✅ RAG local | ⚠️ qua connector, dữ liệu lên cloud | ❌ | ❌ |
| Gợi nhớ theo lịch ôn | ✅ SM-2 + Telegram | ❌ | ✅ (thẻ tự tạo) | ❌ |
| Điều khiển thiết bị trong LAN | ✅ qua MCP | ❌ chạy trên VM cloud | ❌ | ✅ (không có agent hội thoại) |
| Phản ứng theo phút | ✅ | ❌ (vài giờ) | — | ✅ |
| Tự host, không tốn hạn mức Claude | ✅ | ❌ | ✅ | ✅ |

### 2.4 Luật nghiệp vụ
| Mã | Luật |
|---|---|
| BR-01 | Mỗi bản cài phục vụ **một hộ gia đình**; người dùng trong hộ có vai trò `admin`, `member` hoặc `demo`. |
| BR-02 | Người dùng chỉ đọc và sửa dữ liệu kiến thức, thẻ ôn, mục tiêu **của chính mình** (lọc theo `user_id`; dữ liệu người khác trả 404, không phải 403). |
| BR-03 | Mọi thiết bị có mức rủi ro `low` hoặc `high`. Hành động trên thiết bị `high` (khoá cửa, máy sưởi, báo động) **bắt buộc** người dùng xác nhận. |
| BR-04 | Agent chỉ gọi tool nằm trong **danh sách cho phép** của vai trò. Tool mới từ MCP server mặc định bị khoá cho tới khi admin bật. |
| BR-05 | Kết quả trả về từ MCP server bên ngoài là **dữ liệu không tin cậy**; không bao giờ được coi là lệnh. |
| BR-06 | Tài khoản demo dùng kho kiến thức `demo_kb` và **phòng giả riêng**; bị giới hạn 20 câu hỏi/ngày/tài khoản và 200 câu/ngày toàn hệ thống; dữ liệu demo bị xoá lúc 04:00. |
| BR-07 | Thẻ ôn do LLM sinh ra ở trạng thái `draft`; chỉ vào lịch ôn sau khi người dùng duyệt. |
| BR-08 | Mọi hành động lên thiết bị được ghi vào nhật ký (ai, lúc nào, tool, tham số, kết quả), kể cả hành động bị từ chối. |
| BR-09 | Tin nhắn gửi ra ngoài (Telegram) đi qua outbox; gửi lỗi thì thử lại ở tick sau. |

---

## 3. Phạm vi và yêu cầu

### 3.1 Phạm vi theo giai đoạn
| Giai đoạn | Nội dung | Thời gian dự kiến (thô) |
|---|---|---|
| 0. Dọn nền | Merge S0–S3, deploy bản hiện tại, backup | 24/12 – 31/12 |
| 1. 🧠 Kiến thức | Ingest, hybrid RAG có nguồn, eval RAG, thẻ ôn + SM-2, gợi nhớ qua Telegram | 3 tuần |
| 2. 🏠 Phòng | MCP server phòng giả, agent LangGraph có `interrupt()`, guardrails, panel phòng, eval agent | 3 tuần |
| 3. Kết nối | MCP server ra ngoài (Claude/Duet), knowledge graph, thiết bị thật qua Home Assistant, mã nguồn mở | Chưa cam kết |

### 3.2 Yêu cầu chức năng
| Mã | Yêu cầu | Giai đoạn | Ưu tiên |
|---|---|---|---|
| FR-01 | Nạp ghi chú markdown, PDF, URL; chống trùng bằng hash nội dung | 1 | Must |
| FR-02 | Hỏi đáp trên kiến thức của mình, trả lời kèm nguồn (tài liệu, trang/đoạn) | 1 | Must |
| FR-03 | Tìm kiếm hybrid: từ khoá (BM25) + vector, có reranker | 1 | Must |
| FR-04 | Sinh thẻ ôn từ ghi chú bằng LLM; người dùng duyệt, sửa, bỏ | 1 | Must |
| FR-05 | Lập lịch ôn bằng SM-2; gửi thẻ đến hạn qua Telegram; người dùng chấm Quên/Khó/Được/Dễ | 1 | Must |
| FR-06 | Bộ eval RAG chạy được bằng một lệnh, lưu kết quả | 1 | Must |
| FR-07 | Xem trạng thái phòng (thiết bị, cảm biến) theo thời gian thực trên web | 2 | Must |
| FR-08 | Ra lệnh phòng bằng ngôn ngữ tự nhiên qua web hoặc Telegram | 2 | Must |
| FR-09 | Hành động rủi ro cao dừng lại chờ xác nhận (nút Duyệt/Từ chối) | 2 | Must |
| FR-10 | Kịch bản nhiều bước ("đi ngủ") | 2 | Should |
| FR-11 | Nhật ký hành động, lọc theo thiết bị và người | 2 | Must |
| FR-12 | Bộ eval agent (tình huống + prompt injection) | 2 | Must |
| FR-13 | Liên kết tài khoản Telegram với người dùng | 2 | Must |
| FR-14 | Mục tiêu, task có giờ, nhắc khi còn 25% thời gian, cảnh báo tiến độ 21:00 | Đã có (E0.2–E0.3) | — |
| FR-15 | Đăng nhập, TOTP, duyệt đăng ký, chế độ demo có quota | Đã có (B4) | — |
| FR-16 | MCP server đưa kiến thức, mục tiêu, phòng ra cho agent bên ngoài | 3 | Could |
| FR-17 | Gợi ý "ghi chú liên quan" (knowledge graph) | 3 | Could |

### 3.3 Yêu cầu phi chức năng
| Mã | Yêu cầu |
|---|---|
| NFR-01 Hiệu năng | Lệnh phòng có phản hồi đầu tiên < 3 s; hỏi đáp < 8 s (p95); một lệnh chậm không làm trễ nhắc việc (đã có test ở S3) |
| NFR-02 Riêng tư | Embedding chạy local; chỉ đoạn trích liên quan được gửi cho LLM; không log nội dung bí mật hay token |
| NFR-03 Tin cậy | Khởi động lại không mất lịch nhắc, lịch ôn hay yêu cầu đang chờ duyệt (trạng thái nằm trong DB) |
| NFR-04 Bảo mật | JWT + refresh token, TOTP cho admin, CSP, xác thực bắt buộc cho MCP server công khai |
| NFR-05 Chi phí | Chi phí LLM < 5 USD/tháng khi dùng cá nhân; eval có giới hạn số câu hỏi mỗi lần chạy |
| NFR-06 Vận hành | Một container ứng dụng; CI chạy test trước khi deploy; backup 3-2-1 |
| NFR-07 Khả năng kiểm thử | Logic nghiệp vụ là hàm thuần hoặc handler đồng bộ, test được không cần mạng |
| NFR-08 Tính di động | Cài bằng `docker compose up` trên một máy Linux bất kỳ |

---

## 4. Use case

### 4.1 Sơ đồ use case
```mermaid
flowchart LR
    Owner([Chủ nhà / admin])
    Member([Thành viên])
    Demo([Khách demo])
    Ext([Agent bên ngoài<br/>Claude / Duet])
    Clock([Đồng hồ hệ thống])

    subgraph K[🧠 Kiến thức]
        UC1(UC-01 Nạp ghi chú)
        UC2(UC-02 Hỏi đáp có nguồn)
        UC3(UC-03 Duyệt thẻ ôn)
        UC4(UC-04 Ôn bài theo lịch)
        UC5(UC-05 Chạy eval RAG)
    end
    subgraph R[🏠 Phòng]
        UC6(UC-06 Xem trạng thái phòng)
        UC7(UC-07 Ra lệnh phòng)
        UC8(UC-08 Duyệt hành động rủi ro)
        UC9(UC-09 Chạy kịch bản)
        UC10(UC-10 Xem nhật ký)
    end
    subgraph G[Mục tiêu & nhắc việc]
        UC11(UC-11 Quản lý mục tiêu, task)
        UC12(UC-12 Nhận nhắc việc)
    end
    subgraph A[Quản trị]
        UC13(UC-13 Duyệt đăng ký, phân quyền)
        UC14(UC-14 Liên kết Telegram)
        UC15(UC-15 Bật tool MCP)
    end

    Owner --- UC1 & UC2 & UC3 & UC4 & UC5 & UC6 & UC7 & UC8 & UC9 & UC10 & UC11 & UC13 & UC14 & UC15
    Member --- UC1 & UC2 & UC3 & UC4 & UC6 & UC7 & UC11 & UC14
    Demo --- UC2 & UC6 & UC7
    Ext --- UC2 & UC7 & UC11
    Clock --- UC4 & UC12
```

### 4.2 Danh sách use case
| Mã | Tên | Tác nhân | Giai đoạn |
|---|---|---|---|
| UC-01 | Nạp ghi chú | Owner, Member | 1 |
| UC-02 | Hỏi đáp có nguồn | Owner, Member, Demo, Agent ngoài | 1 |
| UC-03 | Duyệt thẻ ôn | Owner, Member | 1 |
| UC-04 | Ôn bài theo lịch | Clock → Owner, Member | 1 |
| UC-05 | Chạy eval RAG | Owner | 1 |
| UC-06 | Xem trạng thái phòng | Owner, Member, Demo | 2 |
| UC-07 | Ra lệnh phòng | Owner, Member, Demo (phòng giả), Agent ngoài | 2 |
| UC-08 | Duyệt hành động rủi ro | Owner (Member nếu được cấp) | 2 |
| UC-09 | Chạy kịch bản | Owner, Member | 2 |
| UC-10 | Xem nhật ký hành động | Owner | 2 |
| UC-11 | Quản lý mục tiêu, task | Owner, Member, Agent ngoài | Đã có |
| UC-12 | Nhận nhắc việc | Clock → Owner | Đã có |
| UC-13 | Duyệt đăng ký, phân quyền | Owner | Đã có |
| UC-14 | Liên kết Telegram | Owner, Member | 2 |
| UC-15 | Bật/tắt tool MCP | Owner | 2 |

### 4.3 Đặc tả use case chính

**UC-02 Hỏi đáp có nguồn**
| | |
|---|---|
| Tác nhân | Owner / Member / Demo |
| Tiền điều kiện | Đã đăng nhập (web) hoặc đã liên kết Telegram; Demo còn quota |
| Luồng chính | 1. Người dùng gõ câu hỏi. 2. Hệ thống kiểm tra quyền và quota. 3. Tìm hybrid trong kho của người dùng (Demo: `demo_kb`). 4. Rerank, lấy top-k đoạn. 5. LLM trả lời chỉ dựa trên các đoạn đó. 6. Trả lời kèm danh sách nguồn. |
| Luồng phụ | 3a. Không có đoạn nào đủ liên quan → trả lời "không tìm thấy trong ghi chú", không bịa. 2a. Hết quota → báo lỗi 429 / tin nhắn hết lượt. |
| Hậu điều kiện | Cuộc hội thoại được lưu; quota tăng 1 nếu là Demo |
| Luật | BR-02, BR-06 |

**UC-04 Ôn bài theo lịch**
| | |
|---|---|
| Tác nhân | Clock (kích hoạt), Owner / Member |
| Tiền điều kiện | Có thẻ `active` với `due_at ≤ now`; tài khoản đã liên kết Telegram |
| Luồng chính | 1. Tick 60 s tìm thẻ đến hạn. 2. Ghi tin nhắn vào outbox. 3. Gửi câu hỏi qua Telegram kèm nút. 4. Người dùng trả lời, bấm Quên/Khó/Được/Dễ. 5. SM-2 tính lại `ease`, `interval_days`, `due_at`. 6. Lưu lượt ôn. |
| Luồng phụ | 3a. Gửi lỗi → outbox thử lại ở tick sau. 4a. Không trả lời trong ngày → thẻ giữ nguyên hạn, không dồn quá N thẻ/ngày. |
| Hậu điều kiện | Thẻ có hạn ôn mới; có một dòng `reviews` |
| Luật | BR-07, BR-09 |

**UC-07 + UC-08 Ra lệnh phòng và duyệt hành động rủi ro**
| | |
|---|---|
| Tác nhân | Owner / Member / Demo |
| Tiền điều kiện | Thiết bị đã khai báo; tool tương ứng đã được bật (BR-04) |
| Luồng chính | 1. Người dùng gõ "tôi đi ngủ". 2. Agent lập kế hoạch: tắt đèn, đóng rèm, khoá cửa. 3. Với thiết bị `low`: gọi tool MCP, ghi nhật ký. 4. Với thiết bị `high`: tạo hành động `proposed`, agent dừng (`interrupt`). 5. Người dùng bấm Duyệt. 6. Agent chạy tiếp, gọi tool, ghi `executed`. 7. Trả lời tóm tắt. |
| Luồng phụ | 5a. Từ chối → `rejected`, agent báo lại. 5b. Không ai duyệt trong 10 phút → `expired`. 3a. MCP server lỗi → `failed`, báo người dùng. |
| Hậu điều kiện | Trạng thái thiết bị cập nhật; mọi bước có trong nhật ký |
| Luật | BR-03, BR-04, BR-05, BR-08 |

---

## 5. Quy trình nghiệp vụ

### 5.1 Nạp kiến thức → thẻ ôn
```mermaid
flowchart TD
    A[Người dùng gửi ghi chú / PDF / URL] --> B{Hash đã tồn tại?}
    B -- có --> Z[Bỏ qua, báo trùng]
    B -- không --> C[Tách đoạn chunk]
    C --> D[Lưu chunk vào SQLite + FTS5]
    C --> E[Embed local, lưu vào Chroma]
    D & E --> F[LLM đề xuất thẻ ôn từ các chunk]
    F --> G[Thẻ trạng thái draft]
    G --> H{Người dùng duyệt?}
    H -- duyệt / sửa --> I[active, due_at = ngày mai]
    H -- bỏ --> J[suspended]
```

### 5.2 Ôn tập ngắt quãng
```mermaid
sequenceDiagram
    participant C as Clock (tick 60s)
    participant B as Command bus
    participant DB as SQLite
    participant O as Outbox
    participant T as Telegram
    actor U as Người dùng
    C->>B: DueCards(now)
    B->>DB: SELECT cards WHERE due_at <= now
    B->>O: ghi tin nhắn câu hỏi
    C->>O: gửi các tin pending
    O->>T: sendMessage + nút
    T->>U: "Q: BM25 khác vector search ở đâu?"
    U->>T: trả lời + bấm "Khó"
    T->>B: GradeCard(card_id, grade=3)
    B->>B: sm2(ease, interval, reps, grade) (hàm thuần)
    B->>DB: UPDATE cards, INSERT reviews
```

### 5.3 Lệnh phòng có xác nhận
```mermaid
sequenceDiagram
    actor U as Người dùng
    participant W as Web / Telegram adapter
    participant G as Agent (LangGraph)
    participant P as Policy (allowlist, risk)
    participant M as MCP client
    participant R as Room MCP server
    participant DB as SQLite (actions, checkpoint)
    U->>W: "tôi đi ngủ"
    W->>G: invoke(thread_id)
    G->>P: kiểm tra light.off
    P-->>G: low → cho phép
    G->>M: call light.off
    M->>R: tools/call
    R-->>M: ok
    G->>DB: action executed
    G->>P: kiểm tra lock.lock
    P-->>G: high → cần duyệt
    G->>DB: action proposed + checkpoint
    G-->>W: interrupt(“Khoá cửa chính?”)
    W->>U: nút Duyệt / Từ chối
    U->>W: Duyệt
    W->>G: resume(thread_id, approved)
    G->>M: call lock.lock
    M->>R: tools/call
    G->>DB: action executed
    G-->>W: "Đã tắt đèn, đóng rèm, khoá cửa."
```

---

## 6. Kiến trúc

### 6.1 Ngữ cảnh hệ thống (C4 mức 1)
```mermaid
flowchart TB
    owner([Chủ nhà, thành viên])
    recruiter([Khách demo])
    ext([Claude Desktop / Duet])
    sys[[Trợ lý AI cá nhân<br/>self-hosted]]
    tg[Telegram Bot API]
    ds[DeepSeek API]
    room[MCP server thiết bị<br/>phòng giả / Home Assistant]
    cf[Cloudflare Tunnel]

    owner -- Telegram --> tg --> sys
    owner -- HTTPS --> cf --> sys
    recruiter -- HTTPS --> cf
    ext -- MCP over HTTPS --> cf
    sys -- LLM --> ds
    sys -- MCP --> room
    sys -- gửi tin --> tg
```

### 6.2 Container (C4 mức 2)
```mermaid
flowchart TB
    subgraph host[Server tại nhà · Docker Compose]
        subgraph app[container: assistant · 1 process, 1 event loop]
            web[FastAPI web + REST]
            bot[Telegram polling]
            mcpS[MCP server ra ngoài]
            clock[Clock: tick 60s, job hằng ngày]
            core[Command bus + features]
        end
        roomS[container: room-mcp<br/>phòng giả]
        sqlite[(SQLite app.db<br/>+ FTS5)]
        agentdb[(SQLite agent.db<br/>LangGraph checkpoints)]
        chroma[(Chroma embedded)]
        hf[(HF cache: bge-small)]
        cfd[cloudflared]
        backup[restic → ổ khác + cloud]
    end
    web & bot & mcpS & clock --> core
    core --> sqlite & agentdb & chroma & hf
    core -- MCP --> roomS
    cfd --> web & mcpS
    sqlite & chroma --> backup
```

### 6.3 Thành phần bên trong (kiến trúc lục giác)
Phụ thuộc chỉ hướng vào trong: feature không import Telegram, FastAPI, `get_engine()` hay client LLM.

```mermaid
flowchart TB
    subgraph adapters_in[Driving adapters]
        A1[Telegram] 
        A2[Web routers]
        A3[CLI]
        A4[MCP server]
        A5[Clock]
    end
    BUS[Command bus<br/>quyền · khoá theo user · log · Unit of Work · to_thread]
    subgraph features[Features]
        F1[knowledge<br/>ingest · ask · eval]
        F2[recall<br/>cards · sm2 · review]
        F3[room<br/>agent graph · policy · actions]
        F4[goals<br/>pace · reminders]
        F5[auth<br/>login · demo · telegram_link]
    end
    subgraph ports[Ports]
        P1[db / UoW]
        P2[llm]
        P3[vector + keyword search]
        P4[tools / MCP client]
        P5[notifier / outbox]
        P6[clock]
    end
    subgraph adapters_out[Driven adapters]
        D1[SQLite / SQLModel]
        D2[DeepSeek · Ollama]
        D3[Chroma · Qdrant · FTS5]
        D4[MCP client SDK]
        D5[Telegram sender]
    end
    adapters_in --> BUS --> features --> ports --> adapters_out
```

### 6.4 Cấu trúc thư mục mục tiêu
```
app/
  bootstrap.py        # composition root
  bus.py              # command bus (đã có, S1)
  features/
    goals/            # đã có (S2)
    knowledge/        # ingest.py · search.py (hybrid) · ask.py · eval.py · api.py
    recall/           # sm2.py (thuần) · cards.py · review.py · api.py
    room/             # graph.py (LangGraph) · policy.py · actions.py · api.py
    auth/             # api.py · tokens.py · totp.py · demo.py · telegram_link.py
  ports/              # db.py · llm.py · search.py · tools.py · notifier.py · clock.py
  adapters/
    telegram/  web/  cli.py  mcp_server/
    sqlite.py  deepseek.py  chroma.py  fts5.py  mcp_client.py
room_mcp/             # MCP server phòng giả (process riêng)
evals/                # rag_cases.yaml · agent_cases.yaml · run.py
data/migrations/      # nguồn schema duy nhất
```

### 6.5 Triển khai
| Thành phần | Nơi chạy | Ghi chú |
|---|---|---|
| `assistant` | Docker trên server nhà (laptop ThinkBook) | Một process: web + bot + clock + MCP server |
| `room-mcp` | Docker, cùng mạng nội bộ | Chỉ `assistant` gọi được |
| `cloudflared` | Docker, image ghim phiên bản | Tên miền `ai.kaitr.dev` |
| CI/CD | GitHub Actions, runner self-hosted | Build image → pytest trong image → deploy (đã có, S0) |
| Backup | restic, chạy theo lịch | Ổ thứ hai + bucket cloud; ping Healthchecks |

---

## 7. Thiết kế cơ sở dữ liệu

### 7.1 Quy ước
- SQLite ở chế độ WAL. **Schema chỉ đến từ `data/migrations/NNN_*.sql`**; `models.py` phải khớp (có test `test_schema_sync.py`).
- Mọi bảng có `created_at`, `updated_at`, `deleted` (xoá mềm). Mọi bảng dữ liệu người dùng có `user_id`.
- Không sửa migration đã chạy; thay đổi = migration mới.
- Checkpoint của LangGraph nằm ở file riêng `agent.db`, do `SqliteSaver` quản lý, không qua migration.
- Vector nằm trong Chroma; bản text của chunk nằm trong SQLite (FTS5) để tìm theo từ khoá và để trích nguồn.

### 7.2 Sơ đồ quan hệ
Bảng đánh dấu ✅ đã có; 🆕 là bảng mới đề xuất; 🗄️ là bảng cũ sẽ lưu trữ.

```mermaid
erDiagram
    users ||--o{ telegram_links : "liên kết"
    users ||--o{ notes : "sở hữu"
    notes ||--o{ note_chunks : "tách thành"
    notes ||--o{ cards : "sinh ra"
    note_chunks ||--o{ cards : "nguồn"
    cards ||--o{ reviews : "lượt ôn"
    users ||--o{ reviews : ""
    users ||--o{ goals : ""
    goals ||--o{ goal_tasks : ""
    goal_tasks ||--o{ progress_logs : ""
    rooms ||--o{ devices : "chứa"
    devices ||--|| device_states : "trạng thái"
    devices ||--o{ actions : ""
    users ||--o{ actions : "yêu cầu / duyệt"
    users ||--o{ outbox : "người nhận"
    users ||--o{ llm_usage : "quota"

    users {
        int id PK
        string username UK
        string password_hash
        string role "admin|member|demo"
        string status "approved|pending|rejected"
    }
    telegram_links {
        int id PK
        int user_id FK
        int telegram_user_id UK
        datetime linked_at
    }
    notes {
        int id PK
        int user_id FK
        string kb "personal|demo"
        string source_type "md|pdf|url|chat"
        string title
        string uri
        string content_hash
        string tags "JSON"
        datetime ingested_at
    }
    note_chunks {
        int id PK
        int note_id FK
        int user_id FK
        int ord
        int page
        text text
        string vector_id "id trong Chroma"
    }
    cards {
        int id PK
        int user_id FK
        int note_id FK
        int chunk_id FK
        text question
        text answer
        string status "draft|active|suspended"
        float ease "mặc định 2.5"
        int interval_days
        int repetitions
        datetime due_at
    }
    reviews {
        int id PK
        int user_id FK
        int card_id FK
        int grade "0-5"
        text answer_text
        int elapsed_ms
        datetime reviewed_at
    }
    rooms {
        int id PK
        string name
        int is_demo
    }
    devices {
        int id PK
        int room_id FK
        string kind "light|ac|curtain|lock|sensor"
        string name
        string risk "low|high"
        string mcp_server
        string external_id
        int enabled
    }
    device_states {
        int device_id PK
        string state "JSON"
        datetime observed_at
    }
    actions {
        int id PK
        int user_id FK
        int device_id FK
        string tool
        string args "JSON"
        string status "proposed|approved|rejected|expired|executed|failed"
        string channel "web|telegram|mcp|clock"
        string thread_id
        int approved_by FK
        string result "JSON"
        datetime executed_at
    }
    outbox {
        int id PK
        int user_id FK
        string channel "telegram"
        string payload "JSON"
        string status "pending|sent|failed"
        int attempts
        datetime next_attempt_at
    }
    goals {
        int id PK
        int user_id FK
        string title
        date deadline
        int total_units
    }
    goal_tasks {
        int id PK
        int user_id FK
        int goal_id FK
        string status "pending|running|done"
        datetime reminded_at
    }
    progress_logs {
        int id PK
        int user_id FK
        int task_id FK
        int minutes
        int units_done
    }
    llm_usage {
        int id PK
        int user_id FK
        date day
        int count
    }
```

### 7.3 Từ điển dữ liệu (bảng mới)
| Bảng | Mục đích | Ràng buộc / chỉ mục chính |
|---|---|---|
| 🆕 `telegram_links` | Nối Telegram id với người dùng; thay cho `ALLOWED_USER_ID` | `UNIQUE(telegram_user_id)`; một user nhiều link được |
| 🆕 `notes` | Tài liệu đã nạp; thay `knowledge_docs` (bảng cũ **chưa có `user_id`**) | `UNIQUE(user_id, content_hash)`; index `(user_id, kb)` |
| 🆕 `note_chunks` + `note_chunks_fts` (FTS5) | Đoạn văn để tìm từ khoá BM25 và trích nguồn | FTS5 trên `text`; `vector_id` khớp với Chroma |
| 🆕 `cards` | Thẻ ôn và trạng thái SM-2 | Index `(user_id, status, due_at)` cho tick |
| 🆕 `reviews` | Lịch sử ôn, để đo tỉ lệ nhớ | Index `(user_id, reviewed_at)` |
| 🆕 `rooms`, `devices` | Mô tả nhà; `risk` quyết định có cần duyệt | `devices.enabled` = tool đã được bật (BR-04) |
| 🆕 `device_states` | Trạng thái hiện tại, đọc nhanh cho panel | Một dòng mỗi thiết bị |
| 🆕 `actions` | Nhật ký và hàng chờ duyệt (BR-03, BR-08) | Index `(status, created_at)`; `thread_id` để `resume` LangGraph |
| 🆕 `outbox` | Tin nhắn chờ gửi, có thử lại (BR-09) | Index `(status, next_attempt_at)` |
| 🆕 `eval_runs` | Kết quả mỗi lần chạy eval (bộ, cấu hình, chỉ số) | Không có `user_id` (dữ liệu hệ thống) |
| ✅ `users`, `revoked_tokens`, `refresh_tokens`, `totp_secrets`, `llm_usage` | Xác thực, demo quota | Giữ nguyên |
| ✅ `goals`, `goal_tasks`, `progress_logs` | Mục tiêu, task, tiến độ | Giữ nguyên |
| ✅ `conversations` | Lịch sử chat | Giữ; khoá theo `u{id}:{session}` |
| 🗄️ `plans`, `tasks`, `knowledge_docs` | Planner cũ, index cũ | Ngừng ghi, giữ để đọc (🔴 Q5 #5) |

**Về `rooms` không có `user_id`:** một bản cài là một hộ (BR-01), phòng dùng chung cho cả hộ, quyền được kiểm tra theo vai trò. Đây là ngoại lệ có chủ ý so với quy ước "mọi bảng có `user_id`". Phòng của demo tách bằng `is_demo`.

### 7.4 Kho vector
| Collection | Nội dung | Ai đọc |
|---|---|---|
| `personal_kb_u{user_id}` | Chunk ghi chú của từng người | Chính người đó |
| `demo_kb` | Ghi chú mẫu | Tài khoản demo |
Mô hình embedding: `BAAI/bge-small-en-v1.5` (local). Cần đánh giá lại nếu ghi chú phần lớn là tiếng Việt (xem rủi ro R5).

---

## 8. Công nghệ sử dụng

| Lớp | Công nghệ | Trạng thái | Lý do chọn |
|---|---|---|---|
| Ngôn ngữ | Python 3.11 | ✅ | Hệ sinh thái AI |
| Web/API | FastAPI 0.138, Uvicorn | ✅ | Async, pydantic tích hợp, OpenAPI |
| Validation, DTO | pydantic 2.13 | ✅ | Dùng chung làm schema cho tool calling |
| ORM, DB | SQLModel 0.0.39 + SQLite (WAL) | ✅ | Một file, đủ cho một hộ, dễ backup |
| Tìm từ khoá | SQLite **FTS5** (BM25) | 🆕 | Có sẵn trong SQLite, không thêm service |
| RAG | LlamaIndex 0.14 | ✅ | Đã dùng; ingest, retriever |
| Vector store | Chroma 1.5 embedded (Qdrant làm phương án) | ✅ | Một process, không thêm container (🔴 Q5 #3) |
| Embedding | sentence-transformers 5.6, `bge-small-en-v1.5` | ✅ | Chạy local, miễn phí |
| Reranker | Cross-encoder nhỏ, ví dụ `bge-reranker-base` | 🆕 | Tăng độ chính xác top-k |
| LLM | DeepSeek qua `OpenAILike`; Ollama làm phương án | ✅ | Rẻ; đổi được qua port `llm` |
| Agent | **LangGraph** + `SqliteSaver` | 🆕 🔴 | `interrupt()` cho human-in-the-loop, checkpoint bền |
| Tool protocol | **MCP** (Python SDK), client và server | 🆕 | Chuẩn mở; Claude/Duet gọi được |
| Ôn tập | SM-2 (tự viết, hàm thuần) | 🆕 | Thuật toán đơn giản, test được |
| Chat | python-telegram-bot 22.8 | ✅ | Polling, không cần IP công khai |
| Xác thực | JWT (PyJWT), bcrypt, pyotp (TOTP) | ✅ | Đã có |
| Frontend | HTML + JS thuần, Mermaid, theme riêng | ✅ | Không cần bước build |
| Kiểm thử | pytest 8.3 | ✅ | Unit, API, gate test |
| Eval | Script `evals/run.py` + bộ YAML; chỉ số hit@k, MRR, faithfulness (LLM-as-judge) | 🆕 | Có số đo đưa vào README |
| Đóng gói | Docker, Docker Compose | ✅ | Cài một lệnh |
| CI/CD | GitHub Actions (runner self-hosted) | ✅ | Đã có gate pytest (S0) |
| Mạng | Cloudflare Tunnel (`cloudflared:2026.12.2`) | ✅ | Không mở port nhà |
| Backup, giám sát | restic, Healthchecks | 🆕 | 3-2-1, ping khi backup xong |
| Thiết bị thật (giai đoạn 3) | Home Assistant qua MCP | 🆕 | Không tự viết driver |

---

## 9. Bảo mật và guardrails

| Mối đe doạ | Biện pháp |
|---|---|
| Người lạ dùng bot | Command bus kiểm tra quyền ở một chỗ; Telegram chưa liên kết bị bỏ qua |
| Người dùng xem dữ liệu người khác | Mọi truy vấn lọc theo `user_id`; trả 404 |
| Prompt injection từ ghi chú, email, kết quả MCP | Coi là dữ liệu (BR-05); tool rủi ro luôn cần người duyệt; bộ eval có case injection |
| Agent gọi tool ngoài ý muốn | Allowlist theo vai trò (BR-04); tool mới mặc định tắt |
| Hành động vật lý nguy hiểm | `risk=high` → `interrupt()`; hết hạn sau 10 phút |
| Lộ token trong log | Đã sửa ở B3; bus không log tham số lệnh |
| Lạm dụng demo, tốn tiền LLM | Quota theo tài khoản và toàn hệ thống, giới hạn token trả lời, rate limit theo IP |
| MCP server công khai bị gọi trái phép | Bắt buộc OAuth hoặc token; chỉ cổng 443 qua Cloudflare |
| Mất dữ liệu | Backup 3-2-1, kiểm tra khôi phục định kỳ |

---

## 10. Rủi ro, quyết định, lộ trình, chỉ số

### 10.1 Rủi ro
| Mã | Rủi ro | Mức | Giảm thiểu |
|---|---|---|---|
| R1 | Thiếu thời gian (TOEIC, phỏng vấn) | Cao | Cắt giai đoạn 2 về agent + MCP, bỏ panel đẹp |
| R2 | LangGraph mới, học chậm | Trung bình | Tuần 4 dành để học; agent tự viết làm phương án |
| R3 | Chi phí LLM khi chạy eval | Thấp | Giới hạn số câu; cache kết quả judge |
| R4 | Hai process cùng ghi Chroma (hiện tại) | Cao | S4 gộp một process trước khi mở rộng RAG |
| R5 | `bge-small-en` kém với tiếng Việt | Trung bình | Eval sớm; cân nhắc model đa ngôn ngữ |
| R6 | Tên "home-assistant" trùng dự án lớn | Trung bình | Đổi tên trước khi mở mã nguồn |

### 10.2 Quyết định
| # | Câu hỏi | Đề xuất | Trạng thái |
|---|---|---|---|
| D1 | Chiến lược refactor | Strangler fig trong repo này | 🔴 chờ chốt (Q5 #1) |
| D2 | Một hay hai process | Một container | 🔴 Q5 #2 |
| D3 | Vector store | Chroma embedded | 🔴 Q5 #3 |
| D4 | Engine cho agent | LangGraph | 🔴 Q5 #4 |
| D5 | Dữ liệu `plans`/`tasks` cũ | Lưu trữ, ngừng ghi | 🔴 Q5 #5 |
| D6 | Mô hình sử dụng | Mỗi hộ tự host, nhiều người dùng trong hộ; **không** multi-tenant SaaS | Đề xuất |
| D7 | Tìm từ khoá | SQLite FTS5 thay vì thêm Elasticsearch | Đề xuất |
| D8 | Thứ tự làm | Kiến thức trước, phòng sau | Đề xuất |

### 10.3 Lộ trình
```mermaid
gantt
    title Lộ trình (ước lượng thô, buổi tối ~8–10 giờ/tuần)
    dateFormat YYYY-MM-DD
    section 0 Dọn nền
    Merge S0–S3, deploy, backup      :g0, 2026-12-24, 8d
    section 1 Kiến thức
    S4 một process, ingest, hybrid    :k1, 2027-01-01, 7d
    Eval RAG, reranker                :k2, after k1, 7d
    Thẻ ôn, SM-2, gợi nhớ Telegram    :k3, after k2, 7d
    section 2 Phòng
    Học LangGraph, room MCP server    :r1, after k3, 7d
    Agent + interrupt + telegram link :r2, after r1, 7d
    Guardrails, panel, eval agent     :r3, after r2, 7d
```

### 10.4 Chỉ số theo dõi
| Chỉ số | Mục tiêu | Nguồn |
|---|---|---|
| RAG hit@5 | ≥ 0.85 | `eval_runs` |
| Faithfulness | ≥ 0.9 | `eval_runs` |
| Tỉ lệ nhớ đúng sau 30 ngày | ≥ 80% | `reviews` |
| Số thẻ ôn mỗi ngày | 10–30 | `reviews` |
| Tỉ lệ đạt eval agent | ≥ 90%; injection 100% | `eval_runs` |
| Hành động `high` không qua duyệt | 0 | `actions` |
| Độ trễ nhắc việc | < 90 s sau thời điểm đến hạn | log tick |
| Chi phí LLM | < 5 USD/tháng | hoá đơn DeepSeek |
