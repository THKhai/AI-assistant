# Câu chuyện sản phẩm: vì sao cần "Phòng điều khiển agent"

> Tài liệu này kể vấn đề bằng một câu chuyện có thật, rồi mới nói giải pháp. Chi tiết kỹ thuật (DB, API, bảo mật) nằm trong `docs/SYSTEM_DESIGN.md`.

| | |
|---|---|
| Ngày | 2026-12-26 |
| Trạng thái | Bản nháp để chủ dự án đọc và sửa |

---

## 1. Một câu nói

**Hôm nay:** anh là người duy nhất biết các session Claude đang làm gì. Anh chép báo cáo từ cửa sổ này sang cửa sổ khác, tự nhớ quyết định cũ, và tự quyết việc tiếp theo giao cho ai.

**Mục tiêu:** app làm phần nhớ và phần chuyển tin. Anh chỉ còn làm hai việc: **đặt mục tiêu** và **duyệt**.

---

## 2. Hiện tại: anh là "router" bằng tay

Cách anh đang làm việc với Claude (tháng 12/2026):

```mermaid
flowchart LR
    Kai((Anh))
    subgraph PC[Máy của anh]
        Coding[Session coding<br/>home-assistant]
        QC[Session QC<br/>home-assistant-qc]
        Mon[Session monitor]
    end
    Duet[Claude Duet<br/>quản gia, điều phối]
    KaiOS[(kai-os<br/>sổ chính trên GitHub)]
    Mem[(memory/*.md<br/>claude/sessions/*.md<br/>QUESTIONS.md)]

    Coding -- "Báo cáo cho Duet" --> Kai
    Kai -- chép, dán --> Duet
    Duet -- "chuyển cho QC" --> Kai
    Kai -- chép, dán --> QC
    QC -- danh sách bug --> Kai
    Kai -- chép, dán --> Coding
    Kai -. tự nhớ, tự ghi .-> KaiOS
    Coding -. tự ghi .-> Mem
    Mon -- "server lỗi" --> Kai
```

Mọi mũi tên đều đi qua anh. Anh vừa là người ra quyết định vừa là "dây điện" nối các session.

### Những chỗ đau

| # | Chỗ đau | Ví dụ thật (12/2026) |
|---|---|---|
| P1 | **Chép tay giữa các session** | Mỗi lượt coding kết thúc bằng "Báo cáo cho Duet". Anh phải chép sang Duet, Duet trả lời, anh lại chép sang QC. |
| P2 | **Không thấy tổng thể** | Muốn biết "QC xong chưa, có xoá test data được chưa" thì phải hỏi Duet, Duet lại phải hỏi QC. |
| P3 | **Quyết định bị chôn trong transcript** | "Token Telegram nào là prod, nào là dev?" đã chốt hôm 24/12, nhưng muốn xem lại thì phải lục hội thoại. |
| P4 | **Session mới mất trí nhớ** | Sau mỗi lần compact hay mở session mới, phải giải thích lại bối cảnh: nhánh nào, đang chờ duyệt gì, đã làm tới đâu. |
| P5 | **Thiết lập phức tạp** | Duet, rule merge folder trên server, `kai-os`, memory, QUESTIONS.md: nhiều nơi lưu, nhiều quy ước, dễ lệch nhau. |

---

## 3. Câu chuyện: một buổi tối bình thường

### Trước (hôm nay)

> **20:00.** Anh mở máy. Có 3 cửa sổ Claude Code từ hôm qua. Anh không nhớ cái nào đang làm gì, phải cuộn lên đọc từng cái.
>
> **20:15.** Session coding báo đã sửa xong bug đăng nhập. Anh chép "Báo cáo cho Duet" sang Duet.
>
> **20:20.** Duet bảo chuyển cho QC. Anh mở cửa sổ QC, dán vào, giải thích thêm nhánh nào, URL nào.
>
> **20:50.** QC trả về 4 bug. Anh chép ngược sang session coding.
>
> **21:10.** Session coding hỏi: "Token bot prod là cái nào?" Anh không nhớ, phải lục lại hội thoại hôm 24/12.
>
> **21:40.** Session coding bị compact. Anh giải thích lại từ đầu.
>
> **22:30.** Anh mệt, chưa kịp ghi gì vào `kai-os`. Hôm sau lại bắt đầu từ chỗ "không nhớ".

Trong 2,5 giờ, phần lớn thời gian là **chép, nhắc lại và tìm lại**, không phải ra quyết định.

### Sau (khi có app)

> **20:00.** Anh mở `ai.kaitr.dev`. Thurday báo: *"3 session. Coding: xong bug đăng nhập, chờ QC. QC: rảnh. Monitor: server ổn."*
>
> **20:02.** Thurday đề xuất: *"Tạo job QC cho nhánh `auto/login-fix`?"* Anh bấm **Duyệt**. Runner trên máy tự mở `claude -p` trong thư mục QC với đủ bối cảnh.
>
> **20:35.** Job QC xong, tìm ra 4 bug. App đề xuất job sửa cho session coding. Anh đọc lướt rồi bấm **Duyệt**.
>
> **21:10.** Session coding cần biết token prod. Nó gọi `get_context` và nhận câu trả lời kèm nguồn: *"Chốt 24/12: bot prod lấy từ GitHub secret, bot dev nằm trong `.env.dev`."* Không ai phải hỏi anh.
>
> **21:40.** Session coding bị compact. Khi mở lại, hook `SessionStart` tự nạp: nhánh, việc đang dở, quyết định liên quan.
>
> **22:00.** Anh đóng máy. Tóm tắt các session đã tự vào bộ nhớ (và `kai-os`).

Anh chỉ làm ba loại việc: **đọc tổng quan, duyệt, ra quyết định**.

---

## 4. Giải pháp: app ở giữa, anh ở trên

```mermaid
flowchart TB
    Kai((Anh<br/>đặt mục tiêu · duyệt))
    subgraph App[Agent Control Room · ai.kaitr.dev]
        Overview[Tổng quan<br/>session nào đang làm gì]
        Memory[Bộ nhớ chung<br/>quyết định · việc dở · tóm tắt]
        Dispatch[Điều phối<br/>chia việc · hàng chờ duyệt]
        Thurday[Thurday<br/>báo cáo bằng lời]
    end
    subgraph PC[Máy của anh]
        Runner[Runner local<br/>đọc transcript · lọc secret · chạy job]
        Coding[Session coding]
        QC[Session QC]
        Mon[Session monitor]
    end
    DS[DeepSeek<br/>tóm tắt · chia việc]

    Kai <--> Thurday
    Kai -- Duyệt / Từ chối --> Dispatch
    Overview & Memory & Dispatch --- Thurday
    Runner -- sự kiện đã lọc --> Overview
    Overview --> Memory
    Dispatch -- job đã duyệt --> Runner
    Runner -- claude -p --> Coding & QC & Mon
    Coding & QC & Mon -- "hook: get_context / report" --> Memory
    Memory & Dispatch <--> DS
```

### Bốn khối, mỗi khối trị một chỗ đau

| Khối | Làm gì | Trị chỗ đau |
|---|---|---|
| **Tổng quan** | Runner đọc transcript, app hiện trạng thái từng session (`active`, `waiting`, `idle`, `error`) và tóm tắt vài dòng | P2 |
| **Bộ nhớ chung** | Gom quyết định, việc dở, tóm tắt session và `kai-os` vào một chỗ hỏi được. Session mới tự lấy ngữ cảnh qua hook hoặc MCP | P3, P4 |
| **Điều phối** | Báo cáo của session tự về app; DeepSeek đề xuất việc tiếp theo; anh duyệt; runner chạy | P1 |
| **Một nơi lưu** | App là nguồn sự thật; `kai-os` thành bản sao dạng file nếu vẫn muốn giữ | P5 |

### Ba nguyên tắc không đổi
1. **Anh luôn duyệt.** App chỉ đề xuất, không tự giao việc.
2. **Secret không rời máy.** Runner lọc trước khi gửi bất cứ thứ gì.
3. **Claude Code vẫn làm việc chính.** App không viết code. App nhớ, chuyển tin và đề xuất.

---

## 5. Tầm nhìn mở rộng: thay dần từng mảnh

App không thay mọi thứ cùng lúc. Mỗi giai đoạn thay **một** việc anh đang làm tay, và giai đoạn trước phải chạy ổn rồi mới làm giai đoạn sau.

```mermaid
flowchart LR
    S0[Hôm nay<br/>anh làm router] --> S1
    S1[M1–M2 · Nhìn<br/>app đọc, chưa thay gì] --> S2
    S2[M3 · Nhớ<br/>thay báo cáo tay + memory] --> S3
    S3[M4 · Điều phối<br/>thay vai trò điều phối của Duet] --> S4
    S4[Sau này · Mở rộng<br/>agent khác, máy khác, người khác]
```

| Giai đoạn | App làm thêm | Anh thôi phải làm | Thành phần được thay |
|---|---|---|---|
| **M1–M2 Nhìn** | Đọc transcript, hiện trạng thái và tóm tắt | Mở từng cửa sổ để xem | (chưa thay; chỉ để kiểm chứng app hiểu đúng) |
| **M3 Nhớ** | `Stop` hook gửi báo cáo về app; `SessionStart` hook / MCP `get_context` nạp ngữ cảnh | Chép "Báo cáo cho Duet"; giải thích lại sau compact; lục tìm quyết định | `memory/*.md`, `claude/sessions/*.md`, phần ghi chép tay vào `kai-os` |
| **M4 Điều phối** | Chia mục tiêu thành job, hàng chờ duyệt, runner chạy `claude -p` | Chép việc từ session này sang session kia; tự nhớ ai làm gì | Vai trò điều phối của Duet; `claude/QUESTIONS.md` thành hàng chờ duyệt |
| **Mở rộng** | Duyệt qua Telegram; nhiều máy chạy runner; agent khác ngoài Claude Code; có thể mở cho người khác tự host | Ngồi trước máy mới duyệt được | Có thể bỏ hẳn Duet nếu phần quản gia cũng chuyển về app |

### Những gì app **không** làm
- Không thay Claude Code. Viết code vẫn là việc của Claude Code.
- Không tự chạy việc khi chưa được duyệt.
- Không làm quản gia, lịch hay nhắc việc (Duet làm tốt). Không quản lý phòng (đã gác lại).

---

## 6. Vì sao đây cũng là portfolio tốt

| Kỹ năng nhà tuyển dụng AI Engineer hỏi | Xuất hiện ở đâu trong app |
|---|---|
| Agent và điều phối nhiều agent | Điều phối bằng LangGraph, human-in-the-loop qua `interrupt()` |
| RAG có trích nguồn và có eval | Bộ nhớ chung: hit@k, faithfulness trên câu hỏi thật về session |
| Tool calling, MCP | MCP server `get_context` / `report` cho Claude Code |
| An toàn LLM | Lọc secret, chống prompt injection từ transcript, allowlist cho job |
| Quan sát hệ thống AI | Timeline, trạng thái, chi phí từng job |
| Đưa lên production | Docker, CI, Cloudflare Tunnel, demo công khai có quota |

Câu kể khi phỏng vấn: *"Tôi chạy nhiều agent Claude Code cùng lúc và mất thời gian chép tin giữa chúng, nên tôi xây một phòng điều khiển để chúng chia sẻ bộ nhớ, còn tôi chỉ duyệt."* Đây là vấn đề có thật, do chính tác giả gặp, và có số đo trước/sau.

---

## 7. Cách biết là đã thành công

| Chỉ số | Hôm nay (ước lượng) | Mục tiêu |
|---|---|---|
| Số lần chép tay giữa các session mỗi buổi | ~5–10 | 0 |
| Thời gian giải thích lại bối cảnh sau compact / session mới | ~5–10 phút | < 1 phút (tự nạp) |
| Thời gian để biết "các session đang làm gì" | ~5 phút | 10 giây |
| Job chạy mà chưa được duyệt | — | 0 |
| Secret lọt khỏi máy | — | 0 |

Con số "hôm nay" là ước lượng. Nên đo thật trong một tuần trước M1 để có số so sánh.
