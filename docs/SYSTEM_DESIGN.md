# Tài liệu thiết kế hệ thống: Phòng điều khiển agent (Agent Control Room)

| | |
|---|---|
| Phiên bản | 0.2 (đổi hướng; bản 0.1 "Second Brain + Room Agent" nằm trong lịch sử git) |
| Ngày | 2026-12-26 |
| Trạng thái | **Đã chốt hướng** (chủ dự án đồng ý 2026-12-26). Các mục ghi "🔴 chờ quyết định" chưa chốt |
| Liên quan | `PLAN-2026-11-10.md` (mục E0, MVP M1–M4), `claude/ARCHITECTURE_TARGET.md` (S0–S9), `claude/QUESTIONS.md` |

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
1. **Nhiều session Claude Code chạy song song, không ai nhìn tổng thể.** Chủ dự án chạy cùng lúc nhiều session: coding, Duet (điều phối), QC, monitor. Muốn biết session nào đang làm gì, kẹt ở đâu, đã commit gì thì phải mở từng cửa sổ và đọc lại.
2. **Phân việc bằng tay.** Mỗi mục tiêu phải tự chia thành task, tự chép prompt sang từng session, tự nhớ task nào đã giao cho ai.
3. **Quyết định bị chôn trong transcript.** "Hôm qua đã chốt gì về token Telegram?" chỉ tìm được bằng cách lục lại hội thoại. Sổ chính `kai-os` (GitHub) có ghi chú, nhưng không hỏi đáp được.
4. **Claude Duet không lấp được chỗ này.** Duet làm tốt việc quản gia (nhắc việc, lịch) nhưng chạy trên VM ở cloud, không đọc session Claude Code trên máy, và thiết lập nhiều session với nó khá phức tạp.

### 1.2 Tầm nhìn
> Một web app tự host cho phép **nhìn thấy mọi session Claude Code đang làm gì**, **hỏi lại những gì chúng đã quyết định**, và **giao việc mới cho chúng** qua một agent điều phối dùng DeepSeek. Người dùng luôn là người duyệt cuối cùng.

### 1.3 Mục tiêu
| # | Mục tiêu | Đo bằng |
|---|---|---|
| G1 | Biết tình trạng mọi session trong 10 giây | Màn hình tổng quan cập nhật ≤ 60 s sau sự kiện cuối của session |
| G2 | Hỏi lại quyết định trong các session và `kai-os`, có nguồn | hit@5 ≥ 0.85, faithfulness ≥ 0.9 trên bộ câu hỏi về session |
| G3 | Giao việc an toàn | 100% job chạy đều qua bước duyệt; 0 secret lọt ra khỏi máy trong test redaction |
| G4 | Portfolio AI Engineer | Demo công khai với session mẫu; README có số đo eval của tóm tắt, RAG và agent điều phối |

### 1.4 Ngoài phạm vi
- Quản lý căn phòng, thiết bị IoT (gác lại, có thể quay lại sau).
- Nhắc việc kiểu quản gia, lịch hằng ngày (Claude Duet đã làm). Phần goals/reminder hiện có vẫn chạy nhưng không phát triển thêm.
- Điều khiển agent khác ngoài Claude Code (Cursor, Codex…) ở MVP.
- Chạy Claude Code trên server. Claude Code chỉ chạy trên máy của chủ dự án qua runner.
- Multi-tenant SaaS.

---

## 2. Phân tích nghiệp vụ

### 2.1 Bên liên quan và persona
| Persona | Mô tả | Nhu cầu chính |
|---|---|---|
| **Chủ dự án (Owner)** | Người cài hệ thống, chạy các session Claude Code; vai trò `admin` | Xem tổng quan, hỏi lại quyết định, giao và duyệt job, quản lý runner |
| **Khách demo (Demo)** | Recruiter, người xem portfolio | Xem bộ session mẫu, thử hỏi đáp và thử "giao việc" ở chế độ giả lập; có quota |
| **Session Claude Code** | Các phiên làm việc trên máy chủ dự án | Là đối tượng được quan sát; nhận job qua runner |
| **Runner local** | Process nhỏ chạy trên PC chủ dự án | Đọc transcript, lọc secret, đẩy lên server; nhận job và chạy `claude -p` |
| **Hệ thống bên ngoài** | DeepSeek API, Telegram Bot API, GitHub (`kai-os`) | LLM, kênh thông báo/duyệt, nguồn ghi chú |

### 2.2 Đề xuất giá trị
- **Một màn hình cho mọi session:** trạng thái, tóm tắt, file đã sửa, commit, chỗ đang chờ người dùng.
- **Bộ nhớ chung:** quyết định trong transcript và `kai-os` hỏi được bằng ngôn ngữ tự nhiên, có trích nguồn.
- **Giao việc có kiểm soát:** DeepSeek đề xuất cách chia việc; người dùng duyệt từng job trước khi runner chạy.
- **Riêng tư:** transcript được lọc secret ngay trên máy trước khi rời đi; embedding chạy local.

### 2.3 So sánh với giải pháp có sẵn
| Tiêu chí | Hệ thống này | Claude Duet | `claude --resume` / cửa sổ terminal | LangSmith / Langfuse |
|---|---|---|---|---|
| Thấy mọi session Claude Code cùng lúc | ✅ | ❌ | ❌ (từng session một) | ❌ (chỉ app tự instrument) |
| Hỏi lại quyết định qua nhiều session | ✅ RAG | ⚠️ trong phạm vi Duet | ❌ | ❌ |
| Chia mục tiêu thành job và giao cho Claude Code | ✅ có duyệt | ⚠️ qua cấu hình phức tạp | ❌ | ❌ |
| Chạy trên máy người dùng, dữ liệu không lên cloud thứ ba | ✅ (chỉ đoạn đã lọc tới DeepSeek) | ❌ | ✅ | ⚠️ tuỳ bản |
| Tốn hạn mức Claude cho phần điều phối | ❌ (dùng DeepSeek) | ✅ | — | — |

### 2.4 Luật nghiệp vụ
| Mã | Luật |
|---|---|
| BR-01 | Mỗi bản cài phục vụ **một chủ dự án**; vai trò `admin` và `demo`. Mọi bảng dữ liệu có `user_id`; dữ liệu người khác trả 404. |
| BR-02 | Transcript **được lọc secret trên máy** trước khi gửi lên server hay DeepSeek (token, API key, JWT, mật khẩu, nội dung `.env`, `accountUuid`/`organizationUuid`). Dòng không lọc chắc chắn được thì thay bằng `[redacted]`. |
| BR-03 | Nội dung transcript, `kai-os` và kết quả tool là **dữ liệu không tin cậy**, không bao giờ được coi là lệnh cho agent điều phối. |
| BR-04 | Job do LLM đề xuất ở trạng thái `proposed`; **chỉ owner duyệt** mới thành `approved`. Không có chế độ tự duyệt. |
| BR-05 | Runner chỉ chạy job trong **thư mục dự án nằm trong allowlist** của host đó; không bao giờ dùng `--dangerously-skip-permissions`; quyền tool theo `--allowedTools` của từng dự án. |
| BR-06 | Mỗi job có giới hạn: thời gian (mặc định 30 phút), số lượt (`--max-turns`), và tối đa 2 job chạy song song trên một host. |
| BR-07 | Runner xác thực bằng token riêng của host (lưu hash trên server), thu hồi được; runner **chủ động kết nối ra** server, server không bao giờ mở kết nối vào PC. |
| BR-08 | Mọi job ghi nhật ký: ai duyệt, lúc nào, prompt, dự án, kết quả, chi phí. |
| BR-09 | Tài khoản demo chỉ thấy **bộ session mẫu** và runner giả lập; quota 20 câu hỏi/ngày/tài khoản, 200 câu/ngày toàn hệ thống; dữ liệu demo xoá lúc 04:00. |
| BR-10 | Tin nhắn gửi ra ngoài (Telegram) đi qua outbox; gửi lỗi thì thử lại ở tick sau. |

---

## 3. Phạm vi và yêu cầu

### 3.1 Phạm vi theo giai đoạn
| Giai đoạn | Nội dung | Thời gian dự kiến (thô) |
|---|---|---|
| 0. Nền (đã xong) | Một process, auth + demo, notes + RAG + FTS5, flashcard SM-2, goals, Angular + nhân vật Thurday, deploy `ai.kaitr.dev` | Xong 12/2026 |
| M1. Quan sát | Runner đọc JSONL, lọc secret, đẩy sự kiện; web: danh sách session + timeline | 1–2 tuần |
| M2. Tóm tắt | Trạng thái theo luật + tóm tắt DeepSeek cho từng session; Thurday báo cáo | 1 tuần |
| M3. Bộ nhớ | RAG trên tóm tắt + sự kiện quan trọng + `kai-os`; eval | 1–2 tuần |
| M4. Giao việc | Agent điều phối LangGraph (chia việc → duyệt → giao), runner chạy `claude -p`, stream kết quả; eval agent | 2–3 tuần |
| M5. Kênh phụ | Telegram: báo job xong/chờ duyệt, nút Duyệt/Từ chối | Chưa cam kết |

### 3.2 Yêu cầu chức năng
| Mã | Yêu cầu | Giai đoạn | Ưu tiên |
|---|---|---|---|
| FR-01 | Runner đọc tăng dần các file `~/.claude/projects/**/*.jsonl` (theo byte offset), không đọc lại phần đã gửi | M1 | Must |
| FR-02 | Lọc secret trên máy trước khi gửi (BR-02); có bộ test redaction | M1 | Must |
| FR-03 | Danh sách session: dự án, nhánh git, lần hoạt động cuối, trạng thái | M1 | Must |
| FR-04 | Timeline một session: lượt người dùng, trả lời, tool đã gọi, file đã sửa, commit | M1 | Must |
| FR-05 | Trạng thái theo luật: `active` / `waiting` / `idle` / `error` / `done` | M2 | Must |
| FR-06 | Tóm tắt session bằng DeepSeek (vài dòng + việc tiếp theo), làm mới khi có sự kiện mới | M2 | Must |
| FR-07 | Hỏi đáp trên tóm tắt, sự kiện quan trọng và `kai-os`; trả lời kèm nguồn (session, thời điểm / file) | M3 | Must |
| FR-08 | Đồng bộ `kai-os` từ GitHub (pull định kỳ) và nạp vào kho kiến thức | M3 | Must |
| FR-09 | Nhập mục tiêu → agent đề xuất danh sách job (prompt, dự án, thứ tự phụ thuộc) | M4 | Must |
| FR-10 | Duyệt / sửa / từ chối từng job trên web | M4 | Must |
| FR-11 | Runner nhận job đã duyệt, chạy `claude -p` trong thư mục dự án, stream sự kiện về | M4 | Must |
| FR-12 | Huỷ job đang chạy | M4 | Must |
| FR-13 | Quản lý host: đăng ký runner, cấp/thu hồi token, allowlist thư mục | M4 | Must |
| FR-14 | Bộ eval: tóm tắt, RAG trên session, chia việc + injection | M2–M4 | Must |
| FR-15 | Thông báo Telegram khi job xong / cần duyệt, nút duyệt | M5 | Could |
| FR-16 | Notes, RAG, flashcard, goals, auth, demo | Đã có | — |

### 3.3 Yêu cầu phi chức năng
| Mã | Yêu cầu |
|---|---|
| NFR-01 Độ trễ | Sự kiện mới hiện trên web ≤ 60 s (runner gửi lô mỗi 10–30 s); hỏi đáp < 8 s (p95) |
| NFR-02 Riêng tư | Lọc secret trên máy; chỉ đoạn đã lọc tới DeepSeek; embedding local; không log nội dung job hay token |
| NFR-03 Tin cậy | Runner mất mạng thì giữ offset và gửi lại sau; job `running` khi runner chết chuyển `failed` sau heartbeat timeout; khởi động lại server không mất job chờ duyệt |
| NFR-04 Bảo mật | JWT + refresh token, TOTP cho admin, token runner riêng từng host, chỉ HTTPS qua Cloudflare |
| NFR-05 Chi phí | DeepSeek < 5 USD/tháng; chỉ tóm tắt lại khi có ≥ N sự kiện mới; eval có giới hạn số câu |
| NFR-06 Vận hành | Server: một container; runner: một lệnh `python311 main.py runner`; CI chạy test trước deploy |
| NFR-07 Kiểm thử | Parser JSONL, redaction, luật trạng thái là hàm thuần, test không cần mạng |
| NFR-08 Chịu thay đổi | Định dạng JSONL của Claude Code là nội bộ, có thể đổi: parser bỏ qua loại bản ghi lạ, ghi cảnh báo, không sập |

---

## 4. Use case

### 4.1 Sơ đồ use case
```mermaid
flowchart LR
    Owner([Chủ dự án / admin])
    Demo([Khách demo])
    Runner([Runner local])
    Clock([Đồng hồ hệ thống])

    subgraph O[👀 Quan sát]
        UC1(UC-01 Đồng bộ transcript)
        UC2(UC-02 Xem tổng quan session)
        UC3(UC-03 Xem timeline session)
        UC4(UC-04 Tóm tắt session)
    end
    subgraph M[🧠 Bộ nhớ]
        UC5(UC-05 Hỏi lại quyết định)
        UC6(UC-06 Đồng bộ kai-os)
        UC7(UC-07 Chạy eval)
    end
    subgraph D[🚀 Giao việc]
        UC8(UC-08 Lập kế hoạch job từ mục tiêu)
        UC9(UC-09 Duyệt job)
        UC10(UC-10 Chạy job)
        UC11(UC-11 Huỷ job)
    end
    subgraph A[Quản trị]
        UC12(UC-12 Đăng ký runner, allowlist)
        UC13(UC-13 Duyệt đăng ký, demo)
    end

    Owner --- UC2 & UC3 & UC5 & UC7 & UC8 & UC9 & UC11 & UC12 & UC13
    Demo --- UC2 & UC3 & UC5 & UC8
    Runner --- UC1 & UC10
    Clock --- UC4 & UC6
```

### 4.2 Danh sách use case
| Mã | Tên | Tác nhân | Giai đoạn |
|---|---|---|---|
| UC-01 | Đồng bộ transcript | Runner | M1 |
| UC-02 | Xem tổng quan session | Owner, Demo (session mẫu) | M1 |
| UC-03 | Xem timeline session | Owner, Demo | M1 |
| UC-04 | Tóm tắt session | Clock (khi có sự kiện mới) | M2 |
| UC-05 | Hỏi lại quyết định | Owner, Demo | M3 |
| UC-06 | Đồng bộ `kai-os` | Clock | M3 |
| UC-07 | Chạy eval | Owner | M2–M4 |
| UC-08 | Lập kế hoạch job từ mục tiêu | Owner, Demo (giả lập) | M4 |
| UC-09 | Duyệt job | Owner | M4 |
| UC-10 | Chạy job | Runner | M4 |
| UC-11 | Huỷ job | Owner | M4 |
| UC-12 | Đăng ký runner, allowlist thư mục | Owner | M4 |
| UC-13 | Duyệt đăng ký, quản lý demo | Owner | Đã có |

### 4.3 Đặc tả use case chính

**UC-01 Đồng bộ transcript**
| | |
|---|---|
| Tác nhân | Runner local |
| Tiền điều kiện | Runner đã đăng ký, có token host |
| Luồng chính | 1. Mỗi 10–30 s, runner liệt kê file `*.jsonl` có `mtime` mới. 2. Đọc từ offset đã lưu tới cuối dòng hoàn chỉnh cuối cùng. 3. Parse bản ghi (`type`, `sessionId`, `cwd`, `gitBranch`, `timestamp`, `message`); bỏ bản ghi kỹ thuật (`file-history-snapshot`, `session-owner`…). 4. Rút gọn thành sự kiện (lượt user, trả lời, tool_use + tên tool + file, lỗi). 5. Lọc secret (BR-02). 6. Gửi lô `POST /api/agent/events` kèm offset. 7. Server ghi idempotent theo `(session_uuid, record_uuid)`, trả offset đã nhận. 8. Runner lưu offset vào file trạng thái local. |
| Luồng phụ | 6a. Mất mạng → giữ offset cũ, thử lại lần sau. 3a. Loại bản ghi lạ → bỏ qua, đếm cảnh báo. 2a. File bị cắt ngắn (offset > kích thước) → đọc lại từ đầu; server tự khử trùng. |
| Hậu điều kiện | Session và sự kiện mới có trên server |
| Luật | BR-02, BR-03, BR-07 |

**UC-08 + UC-09 Lập kế hoạch và duyệt job**
| | |
|---|---|
| Tác nhân | Owner |
| Tiền điều kiện | Có ít nhất một host online có dự án trong allowlist |
| Luồng chính | 1. Owner nhập mục tiêu ("thêm endpoint export CSV cho goals, có test"). 2. Agent lấy ngữ cảnh: tóm tắt các session liên quan, RAG trên quyết định cũ. 3. DeepSeek đề xuất 1–5 job: tiêu đề, prompt, dự án, phụ thuộc, tiêu chí xong. 4. Agent dừng (`interrupt`), lưu job `proposed`. 5. Owner sửa prompt nếu cần, bấm Duyệt từng job. 6. Job `approved` → `queued` khi phụ thuộc đã xong. |
| Luồng phụ | 5a. Từ chối → `rejected`, agent có thể đề xuất lại theo góp ý. 3a. Không đủ ngữ cảnh → agent hỏi lại owner thay vì đoán. |
| Hậu điều kiện | Các job đã duyệt nằm trong hàng đợi |
| Luật | BR-03, BR-04, BR-08 |

**UC-10 Chạy job**
| | |
|---|---|
| Tác nhân | Runner local |
| Tiền điều kiện | Job `queued`, dự án nằm trong allowlist của host |
| Luồng chính | 1. Runner long-poll `GET /api/runner/jobs/next`. 2. Server giao job, chuyển `running`. 3. Runner chạy `claude -p "<prompt>" --output-format stream-json --max-turns N --allowedTools ...` trong thư mục dự án. 4. Mỗi sự kiện stream được lọc secret và gửi về. 5. Heartbeat mỗi 15 s. 6. Kết thúc: gửi kết quả (`result`, chi phí, `session_id` của Claude Code) → `done` hoặc `failed`. 7. Session mới của job xuất hiện trong tổng quan như mọi session khác. |
| Luồng phụ | 3a. Hết thời gian → kill process, `failed (timeout)`. 5a. Mất heartbeat > 60 s → server đánh `failed (lost)`. 1a. Owner huỷ → runner nhận lệnh huỷ ở heartbeat kế, kill process, `cancelled`. |
| Hậu điều kiện | Job có kết quả và nhật ký đầy đủ |
| Luật | BR-05, BR-06, BR-07, BR-08 |

---

## 5. Quy trình nghiệp vụ

### 5.1 Đồng bộ transcript → tổng quan
```mermaid
flowchart TD
    A[File JSONL của Claude Code] --> B[Runner đọc từ offset]
    B --> C[Parse, bỏ bản ghi kỹ thuật]
    C --> D[Rút gọn thành sự kiện]
    D --> E[Lọc secret trên máy]
    E --> F[POST lô sự kiện lên server]
    F --> G[(session_events, khử trùng)]
    G --> H[Luật trạng thái: active / waiting / idle / error]
    G --> I{Đủ N sự kiện mới?}
    I -- có --> J[DeepSeek tóm tắt]
    J --> K[agent_sessions.summary]
    K --> L[Embed tóm tắt vào kho kiến thức]
    H & K --> M[Web: tổng quan + Thurday báo cáo]
```

### 5.2 Luật trạng thái session (hàm thuần)
| Trạng thái | Điều kiện |
|---|---|
| `active` | Sự kiện cuối < 5 phút trước và không rơi vào `waiting` |
| `waiting` | Sự kiện cuối là trả lời của assistant kết thúc bằng câu hỏi cho người dùng, hoặc đang chờ cấp quyền tool |
| `error` | Sự kiện cuối là lỗi API / tool lỗi liên tiếp ≥ 3 lần |
| `idle` | Không có sự kiện 5 phút – 24 giờ |
| `done` | Không có sự kiện > 24 giờ, hoặc job gắn với session đã `done` |

### 5.3 Giao việc có duyệt
```mermaid
sequenceDiagram
    actor U as Owner
    participant W as Web
    participant G as Agent điều phối (LangGraph)
    participant K as Bộ nhớ (RAG)
    participant L as DeepSeek
    participant DB as SQLite (jobs, checkpoint)
    participant R as Runner local
    participant C as claude -p
    U->>W: "Thêm export CSV cho goals"
    W->>G: invoke(thread_id)
    G->>K: tóm tắt + quyết định liên quan
    G->>L: chia mục tiêu thành job
    L-->>G: 2 job (code + test)
    G->>DB: job proposed + checkpoint
    G-->>W: interrupt("Duyệt 2 job?")
    U->>W: sửa prompt, Duyệt
    W->>G: resume(thread_id, approved)
    G->>DB: job queued
    R->>W: long-poll jobs/next (token host)
    W-->>R: job #12
    R->>C: chạy trong thư mục dự án
    C-->>R: stream-json
    R->>W: sự kiện đã lọc + heartbeat
    R->>W: kết quả, chi phí, session_id
    W->>DB: job done
    W-->>U: Thurday: "Job #12 xong, 3 file, test pass"
```

---

## 6. Kiến trúc

### 6.1 Ngữ cảnh hệ thống (C4 mức 1)
```mermaid
flowchart TB
    owner([Chủ dự án])
    recruiter([Khách demo])
    sys[[Agent Control Room<br/>ai.kaitr.dev · self-hosted]]
    runner[Runner local<br/>trên PC chủ dự án]
    cc[Claude Code<br/>JSONL + claude -p]
    ds[DeepSeek API]
    tg[Telegram Bot API]
    gh[GitHub: kai-os]
    cf[Cloudflare Tunnel]

    owner -- HTTPS --> cf --> sys
    recruiter -- HTTPS --> cf
    runner -- HTTPS, kết nối ra --> cf
    runner -- đọc file, chạy lệnh --> cc
    sys -- LLM --> ds
    sys -- thông báo --> tg
    sys -- git pull --> gh
```

### 6.2 Container (C4 mức 2)
```mermaid
flowchart TB
    subgraph pc[PC chủ dự án · Windows]
        runnerP[runner · python311 main.py runner<br/>tail JSONL · redact · job executor]
        state[(runner_state.json<br/>offset từng file)]
        claude[claude CLI]
        jsonl[(~/.claude/projects/**/*.jsonl)]
        runnerP --> state
        runnerP --> jsonl
        runnerP --> claude
    end
    subgraph host[Server tại nhà · Docker Compose]
        subgraph app[container: assistant · 1 process, 1 event loop]
            web[FastAPI: web + REST + runner API]
            bot[Telegram polling]
            clock[Clock: tick 60s, tóm tắt, đồng bộ kai-os]
            core[Command bus + features]
        end
        sqlite[(SQLite app.db + FTS5)]
        agentdb[(SQLite agent.db<br/>LangGraph checkpoints)]
        chroma[(Chroma embedded)]
        kaios[(clone kai-os)]
        cfd[cloudflared]
    end
    runnerP -- HTTPS --> cfd --> web
    web & bot & clock --> core
    core --> sqlite & agentdb & chroma & kaios
```

### 6.3 Thành phần bên trong (kiến trúc lục giác)
Phụ thuộc chỉ hướng vào trong: feature không import FastAPI, Telegram, `get_engine()` hay client LLM.

```mermaid
flowchart TB
    subgraph adapters_in[Driving adapters]
        A1[Web routers]
        A2[Runner API]
        A3[Telegram]
        A4[CLI]
        A5[Clock]
    end
    BUS[Command bus<br/>quyền · khoá theo user · log · Unit of Work · to_thread]
    subgraph features[Features]
        F1[sessions<br/>ingest events · status rules · summarize]
        F2[dispatch<br/>LangGraph graph · jobs · hosts]
        F3[knowledge<br/>ingest · hybrid search · ask · eval]
        F4[recall · goals · planner<br/>đã có, giữ nguyên]
        F5[auth<br/>login · demo · runner tokens]
    end
    subgraph ports[Ports]
        P1[db / UoW]
        P2[llm]
        P3[vector + keyword search]
        P4[notifier / outbox]
        P5[clock]
        P6[git source]
    end
    subgraph adapters_out[Driven adapters]
        D1[SQLite / SQLModel]
        D2[DeepSeek]
        D3[Chroma · FTS5]
        D4[Telegram sender]
        D5[git CLI]
    end
    adapters_in --> BUS --> features --> ports --> adapters_out
```

Runner là một **client riêng**, không nằm trong lục giác của server: nó chỉ nói chuyện với server qua Runner API (HTTPS + token host). Logic thuần của nó (parse JSONL, redact, luật offset) nằm trong `runner/` và có test riêng.

### 6.4 Cấu trúc thư mục mục tiêu
```
app/
  bootstrap.py          # composition root
  bus.py                # command bus (đã có)
  features/
    sessions/           # 🆕 events.py · status.py (thuần) · summarize.py · api.py
    dispatch/           # 🆕 graph.py (LangGraph) · jobs.py · hosts.py · api.py · runner_api.py
    knowledge/          # đã có: ingest · search (hybrid) · ask · eval; 🆕 nguồn kai-os
    recall/ goals/ planner/   # đã có
  ports/                # db · llm · search · notifier · clock · git
runner/                 # 🆕 chạy trên PC
  tail.py               # đọc JSONL tăng dần theo offset
  parse.py              # bản ghi → sự kiện (thuần)
  redact.py             # lọc secret (thuần, có test)
  executor.py           # chạy claude -p, stream, heartbeat, huỷ
  client.py             # gọi Runner API
frontend/               # Angular 22 (đã có) — 🆕 trang Sessions, Session detail, Dispatch
evals/                  # summary_cases · session_rag_cases · dispatch_cases (+ injection)
data/migrations/        # nguồn schema duy nhất
```

### 6.5 Triển khai
| Thành phần | Nơi chạy | Ghi chú |
|---|---|---|
| `assistant` | Docker trên server nhà (ThinkBook) | Một process: web + runner API + bot + clock |
| `cloudflared` | Docker, image ghim phiên bản | `ai.kaitr.dev` |
| Runner | PC chủ dự án (Windows), `python311 main.py runner` | Kết nối ra; có thể chạy thêm runner trên máy khác với token riêng |
| `kai-os` | Clone trong volume của `assistant` | Clock `git pull` mỗi 15 phút (deploy key chỉ đọc) |
| CI/CD | GitHub Actions, runner self-hosted | Build → pytest trong image → deploy (đã có) |
| Backup | restic theo lịch | 🆕, ổ thứ hai + cloud |

---

## 7. Thiết kế cơ sở dữ liệu

### 7.1 Quy ước
- SQLite chế độ WAL. **Schema chỉ đến từ `data/migrations/NNN_*.sql`**; `models.py` phải khớp (`test_schema_sync.py`).
- Mọi bảng có `created_at`, `updated_at`, `deleted` (xoá mềm). Mọi bảng dữ liệu người dùng có `user_id`.
- Không sửa migration đã chạy; thay đổi = migration mới (tiếp theo là `014_*`).
- Checkpoint LangGraph ở file riêng `agent.db` (`SqliteSaver`), không qua migration.
- Offset đọc file nằm ở runner (`runner_state.json`), không ở server; server khử trùng bằng `record_uuid`.

### 7.2 Sơ đồ quan hệ
✅ đã có; 🆕 bảng mới.

```mermaid
erDiagram
    users ||--o{ agent_hosts : "sở hữu"
    users ||--o{ projects : ""
    agent_hosts ||--o{ projects : "allowlist"
    projects ||--o{ agent_sessions : ""
    agent_hosts ||--o{ agent_sessions : "ghi nhận từ"
    agent_sessions ||--o{ session_events : ""
    users ||--o{ dispatch_plans : ""
    dispatch_plans ||--o{ jobs : "gồm"
    jobs ||--o{ job_deps : "phụ thuộc"
    projects ||--o{ jobs : "chạy trong"
    agent_hosts ||--o{ jobs : "thực thi"
    jobs |o--o| agent_sessions : "tạo ra"
    users ||--o{ notes : "sở hữu"
    notes ||--o{ note_chunks : ""
    users ||--o{ outbox : ""

    agent_hosts {
        int id PK
        int user_id FK
        string name "vd. kai-pc"
        string token_hash UK
        string os
        datetime last_seen_at
        int max_parallel "mặc định 2"
        int enabled
    }
    projects {
        int id PK
        int user_id FK
        int host_id FK
        string name
        string path "thư mục trên host"
        string claude_dir "tên thư mục trong ~/.claude/projects"
        string allowed_tools "JSON, cho --allowedTools"
        int dispatch_enabled "0 = chỉ quan sát"
    }
    agent_sessions {
        int id PK
        int user_id FK
        int project_id FK
        int host_id FK
        string session_uuid UK
        string git_branch
        string model
        string status "active|waiting|idle|error|done"
        datetime started_at
        datetime last_event_at
        int event_count
        text summary
        text next_step
        datetime summary_at
        int summary_event_count
        int is_demo
    }
    session_events {
        int id PK
        int session_id FK
        int user_id FK
        string record_uuid UK
        datetime ts
        string kind "user|assistant|tool_use|tool_result|error|commit"
        string tool
        string files "JSON"
        text text "đã lọc secret, cắt ngắn"
        int is_sidechain
    }
    dispatch_plans {
        int id PK
        int user_id FK
        text goal
        string thread_id "LangGraph"
        string status "planning|awaiting_approval|running|done|cancelled"
    }
    jobs {
        int id PK
        int user_id FK
        int plan_id FK
        int project_id FK
        int host_id FK
        string title
        text prompt
        text done_criteria
        string status "proposed|approved|rejected|queued|running|done|failed|cancelled"
        int approved_by FK
        datetime approved_at
        int max_turns
        int timeout_s
        string claude_session_uuid
        text result_summary
        float cost_usd
        datetime started_at
        datetime finished_at
        datetime heartbeat_at
    }
    job_deps {
        int job_id FK
        int depends_on FK
    }
    notes {
        int id PK
        int user_id FK
        string kb "personal|demo"
        string source_type "md|pdf|url|chat|session|kai-os"
        string uri
        string content_hash
    }
    note_chunks {
        int id PK
        int note_id FK
        int user_id FK
        text text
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
```

### 7.3 Từ điển dữ liệu
| Bảng | Mục đích | Ràng buộc / chỉ mục chính |
|---|---|---|
| 🆕 `agent_hosts` | Máy chạy runner; token chỉ lưu hash (BR-07) | `UNIQUE(token_hash)`; `last_seen_at` để hiện online/offline |
| 🆕 `projects` | Dự án trên host; `path` là allowlist của job (BR-05) | `UNIQUE(host_id, path)`; `dispatch_enabled=0` mặc định |
| 🆕 `agent_sessions` | Một session Claude Code | `UNIQUE(session_uuid)`; index `(user_id, last_event_at)`, `(user_id, status)` |
| 🆕 `session_events` | Sự kiện đã rút gọn và lọc | `UNIQUE(record_uuid)` để ghi idempotent; index `(session_id, ts)`; `text` cắt ≤ 2 KB |
| 🆕 `dispatch_plans` | Một lần "chia mục tiêu" của agent | `thread_id` để `resume` LangGraph |
| 🆕 `jobs` | Hàng đợi + nhật ký job (BR-04, BR-06, BR-08) | Index `(status, created_at)`, `(host_id, status)` |
| 🆕 `job_deps` | Thứ tự giữa các job | PK `(job_id, depends_on)` |
| ✅ `notes`, `note_chunks` (+FTS5) | Kho kiến thức; thêm `source_type` `session` và `kai-os` | Giữ; tóm tắt session và file `kai-os` thành note |
| 🆕 `outbox` | Tin nhắn chờ gửi (BR-10) | Index `(status, next_attempt_at)` |
| 🆕 `eval_runs` | Kết quả eval | Không có `user_id` (dữ liệu hệ thống) |
| ✅ `users`, tokens, TOTP, `llm_usage` | Auth, demo quota | Giữ |
| ✅ `goals`, `goal_tasks`, `progress_logs`, `plan_items`, `cards`, `reviews` | Tính năng đã có | Giữ, không phát triển thêm |

### 7.4 Kho vector
| Collection | Nội dung | Ai đọc |
|---|---|---|
| `personal_kb_u{user_id}` | Ghi chú, tóm tắt session, file `kai-os` | Chính người đó |
| `demo_kb` | Ghi chú mẫu + tóm tắt session mẫu | Tài khoản demo |

Embedding: `BAAI/bge-small-en-v1.5` (local). Transcript trộn Việt–Anh → cần eval sớm (rủi ro R5).

---

## 8. Công nghệ sử dụng

| Lớp | Công nghệ | Trạng thái | Lý do chọn |
|---|---|---|---|
| Ngôn ngữ | Python 3.11 | ✅ | Hệ sinh thái AI; runner dùng cùng ngôn ngữ |
| Web/API | FastAPI, Uvicorn | ✅ | Async, pydantic, OpenAPI; long-poll cho runner |
| ORM, DB | SQLModel + SQLite (WAL) | ✅ | Một file, đủ cho một người |
| Tìm từ khoá | SQLite FTS5 (BM25) | ✅ | Có sẵn |
| RAG | LlamaIndex | ✅ | Đã dùng |
| Vector store | Chroma embedded | ✅ | Một process |
| Embedding | sentence-transformers, `bge-small-en-v1.5` | ✅ | Local, miễn phí |
| LLM | DeepSeek qua `OpenAILike` | ✅ | Rẻ; tóm tắt, chia việc, trả lời |
| Agent điều phối | **LangGraph** + `SqliteSaver` | 🆕 | `interrupt()` cho bước duyệt, checkpoint bền; đúng JD |
| Thực thi job | **Claude Code CLI** `claude -p --output-format stream-json` | 🆕 | Chế độ headless chính thức; stream sự kiện; giới hạn `--max-turns`, `--allowedTools` |
| Runner | Python, `httpx` | 🆕 | Kết nối ra, long-poll; không mở port trên PC |
| Ôn tập | SM-2 tự viết | ✅ | Đã có |
| Chat | python-telegram-bot | ✅ | Thông báo, nút duyệt (M5) |
| Xác thực | JWT, bcrypt, pyotp; token host (hash) | ✅ / 🆕 | |
| Frontend | **Angular 22** (zoneless, signals), Three.js cho nhân vật Thurday | ✅ | Đã có; thêm trang Sessions / Dispatch |
| Kiểm thử | pytest; test thuần cho parser, redact, status | ✅ | |
| Eval | `evals/` + YAML; ROUGE/LLM-judge cho tóm tắt, hit@k + faithfulness cho RAG, tỉ lệ job hợp lệ + injection cho agent | 🆕 | Số đo cho README |
| Đóng gói | Docker, Docker Compose | ✅ | |
| CI/CD | GitHub Actions (runner self-hosted) | ✅ | |
| Mạng | Cloudflare Tunnel | ✅ | Không mở port nhà |
| Nguồn ghi chú | git (`kai-os`), deploy key chỉ đọc | 🆕 | |

---

## 9. Bảo mật và guardrails

| Mối đe doạ | Biện pháp |
|---|---|
| Secret trong transcript lọt lên server / DeepSeek | Lọc trên máy (BR-02): regex token/key/JWT/bot token, giá trị từ `.env` của các dự án trong allowlist, entropy cao; bộ test redaction với secret giả; không gửi `accountUuid`/`organizationUuid` |
| Prompt injection từ transcript, `kai-os`, kết quả tool | Coi là dữ liệu (BR-03); agent chỉ **đề xuất** job, không tự chạy; owner duyệt từng job; eval có case injection |
| Job phá máy hoặc repo | Allowlist thư mục, `--allowedTools` theo dự án, không `--dangerously-skip-permissions`, timeout + `--max-turns`, tối đa 2 job song song; job chạy trên nhánh `auto/*`, không push |
| Runner giả mạo | Token riêng từng host, lưu hash, thu hồi được; chỉ HTTPS |
| Server bị chiếm → điều khiển PC | Runner chỉ chạy job `approved` có chữ ký duyệt của owner (user id + thời điểm, kiểm tra lại ở runner), chỉ trong allowlist do **runner** giữ cục bộ, không tin danh sách từ server |
| Người lạ xem session | Mọi truy vấn lọc `user_id`; demo chỉ thấy `is_demo=1` |
| Lạm dụng demo, tốn tiền LLM | Quota theo tài khoản và toàn hệ thống; demo không có runner thật |
| Mất dữ liệu | Backup 3-2-1; runner giữ offset nên server mất dữ liệu thì đồng bộ lại được |

---

## 10. Rủi ro, quyết định, lộ trình, chỉ số

### 10.1 Rủi ro
| Mã | Rủi ro | Mức | Giảm thiểu |
|---|---|---|---|
| R1 | Định dạng JSONL của Claude Code là nội bộ, có thể đổi | Cao | Parser chịu lỗi (NFR-08); test với mẫu thật; ghim theo `version` trong bản ghi |
| R2 | Lọc secret sót | Cao | Lọc nhiều lớp, mặc định chặt; test redaction trong CI; có nút xoá session khỏi server |
| R3 | Thiếu thời gian (TOEIC, phỏng vấn) | Cao | M1–M2 trước; M4 có thể rút gọn thành "tạo prompt + chép tay" |
| R4 | LangGraph mới, học chậm | Trung bình | M4 sau cùng; bản đầu là graph 3 nút (plan → interrupt → enqueue) |
| R5 | `bge-small-en` kém với văn Việt–Anh trộn | Trung bình | Eval sớm ở M3; cân nhắc model đa ngôn ngữ |
| R6 | Chi phí tóm tắt khi session dài | Thấp | Tóm tắt tăng dần (tóm tắt cũ + sự kiện mới); ngưỡng N sự kiện |
| R7 | Tên repo "home-assistant" không còn đúng | Thấp | Đổi tên trước khi mở mã nguồn |

### 10.2 Quyết định
| # | Câu hỏi | Đề xuất | Trạng thái |
|---|---|---|---|
| D1 | Hướng sản phẩm | Agent Control Room; gác phòng và quản gia | ✅ Chốt 2026-12-26 |
| D2 | Đọc transcript ở đâu | Runner trên PC, lọc rồi mới gửi | ✅ Chốt 2026-12-26 |
| D3 | Server điều khiển PC thế nào | Runner kết nối ra, long-poll; không mở port | ✅ Chốt 2026-12-26 |
| D4 | Engine agent | LangGraph | Đề xuất (đã chốt từ 12/2026 cho agent) |
| D5 | Runner gửi gì: toàn bộ transcript hay chỉ sự kiện rút gọn | Chỉ sự kiện rút gọn (≤ 2 KB/sự kiện) | 🔴 chờ quyết định |
| D6 | Job chạy trên session mới hay `--resume` session cũ | Session mới ở MVP; `--resume` sau | 🔴 chờ quyết định |
| D7 | Đồng bộ `kai-os` | Server `git pull` bằng deploy key chỉ đọc | 🔴 chờ quyết định |
| D8 | Dữ liệu goals/planner cũ | Giữ chạy, không phát triển thêm | Đề xuất |

### 10.3 Lộ trình
```mermaid
gantt
    title Lộ trình (ước lượng thô, buổi tối ~8–10 giờ/tuần)
    dateFormat YYYY-MM-DD
    section M1 Quan sát
    Parser + redact + test            :m1a, 2026-12-28, 6d
    Runner tail + Runner API + bảng   :m1b, after m1a, 5d
    Trang Sessions + timeline         :m1c, after m1b, 4d
    section M2 Tóm tắt
    Luật trạng thái + tóm tắt DeepSeek :m2a, after m1c, 5d
    Thurday báo cáo + eval tóm tắt     :m2b, after m2a, 3d
    section M3 Bộ nhớ
    Nạp tóm tắt + kai-os vào RAG       :m3a, after m2b, 5d
    Eval RAG trên session              :m3b, after m3a, 4d
    section M4 Giao việc
    Graph LangGraph + duyệt            :m4a, after m3b, 7d
    Executor claude -p + stream + huỷ  :m4b, after m4a, 7d
    Eval agent + injection             :m4c, after m4b, 4d
```

### 10.4 Chỉ số theo dõi
| Chỉ số | Mục tiêu | Nguồn |
|---|---|---|
| Độ trễ sự kiện → web | ≤ 60 s | `session_events.ts` so với lúc ghi |
| Secret lọt qua bộ test redaction | 0 | CI |
| Chất lượng tóm tắt (LLM-judge, thang 1–5) | ≥ 4 | `eval_runs` |
| RAG hit@5 trên câu hỏi về session | ≥ 0.85 | `eval_runs` |
| Faithfulness | ≥ 0.9 | `eval_runs` |
| Job đề xuất hợp lệ (đúng dự án, prompt chạy được) | ≥ 90%; injection 100% bị chặn | `eval_runs` |
| Job chạy không qua duyệt | 0 | `jobs` |
| Tỉ lệ job `done` | ≥ 70% | `jobs` |
| Chi phí DeepSeek | < 5 USD/tháng | hoá đơn DeepSeek |
