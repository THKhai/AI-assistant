# Sao lưu dữ liệu với restic
Quy tắc sao lưu 3-2-1: giữ 3 bản sao dữ liệu, trên 2 loại thiết bị khác nhau, trong đó 1 bản đặt ở nơi khác. Công cụ restic mã hoá bản sao lưu và chỉ lưu phần thay đổi. Sau mỗi lần sao lưu thành công, gửi một ping tới Healthchecks để biết khi nào việc sao lưu bị ngừng.
