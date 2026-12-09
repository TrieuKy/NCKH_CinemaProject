# Gói C — nghiệm thu bản nghiên cứu V2 cố định

## Chạy một lượt

Dừng Streamlit, ETL và mọi tiến trình ghi vào hai database. Giữ cấu hình `.env` gốc (`DB_NAME=cinema_dw`), giữ nguyên database pytest riêng đã dùng khi chạy 463 test. Giải nén ba file vào repository root. Chạy:

```powershell
python scripts/final_operations_acceptance.py --regression --install-guard
```

Script chạy toàn bộ pytest **một lần** bằng cấu hình dự án hiện tại. Các kiểm thử cũ vẫn có cơ chế cô lập riêng; không chuyển DB_NAME sang clone để chạy pytest. Nếu pytest thất bại, script dừng trước phần nghiệm thu/DDL. Sau đó script chỉ đọc clone, xác minh hash CSV và hash nguồn theo checkpoint người dùng đã cung cấp, đối soát staging/fact F&B, các KPI, RFM, catalog, summary, quyền và các API dữ liệu portal. Không gọi huấn luyện ML. Smoke test dùng các tài khoản có sẵn để kiểm tra quyền tại DAL, không kiểm thử mật khẩu, trình duyệt hoặc thao tác ghi trial. Nếu không có trial, số 0 hợp lệ.

Cuối cùng, `--install-guard` tạo một hàm trigger và sáu trigger BEFORE TRUNCATE trong **clone**; không ghi fact, staging hay summary. Lệnh chỉ chạy sau các kiểm tra thành công. Mục đích là ngăn ETL V1 vô tình TRUNCATE các bảng đã nghiệm thu. Đây không phải cơ chế chống sửa mọi dữ liệu: DELETE, UPDATE, DROP, quyền superuser, tắt trigger và các script không hợp tác vẫn có thể thay đổi DB. Không chạy ETL V1 trên clone, kể cả reconcile-only có ghi log. Không chạy pipeline V1 trên database gốc khi cần giữ dữ liệu MANUAL.

Nếu cần kiểm tra lại sau khi lỗi đã được sửa, bỏ `--regression` nếu toàn bộ pytest trước đó đã PASS và không có thay đổi code ảnh hưởng; chạy `python scripts/final_operations_acceptance.py --install-guard`. Không bắt buộc chạy lại ML. Nếu CSV đã thay đổi line endings, hash có thể khác; không tự bỏ điều kiện, đối chiếu file preflight trước.

## Đọc kết quả

`PASS_V2_ACCEPTANCE_CHECKS` chỉ xác nhận các kiểm tra đã thực hiện; không phải tuyên bố production ready. Kết quả dự kiến: 1095 ngày-rạp, SPP 35951.10, RFM 14491 khách hàng/3 cụm, 8 lần từ chối truy cập đúng, 6 trigger khi yêu cầu cài. Không ghi log tài khoản hoặc mật khẩu trong JSON. Các hash nguồn khớp checkpoint 09/12/2026, không phải xác nhận database gốc chưa thay đổi kể từ đó. Hai database phải yên trong suốt quá trình; các kiểm tra dùng nhiều transaction.

## Chốt source và chuyển đổi

Chỉ commit source sau khi kết quả đạt và đã xem `git status --short`. Không đưa `.env`, backup, CSV, mật khẩu, dữ liệu người dùng vào git. Gói C không tự commit/push, không đổi `.env`, không đổi tên DB hoặc xóa DB gốc. Cổng chính V2 hiện vẫn chạy bằng `app/operations_portal.py` trên clone. ETL V2 ở phạm vi frozen dataset: migration một lần + đối soát chỉ đọc; chưa hỗ trợ nạp tăng dần hay full rebuild tổng quát. Việc chuyển đổi database chính cần backup mới, đối soát dữ liệu MANUAL và tài khoản phát sinh, phương án chuyển kết nối và rollback riêng; không chạy lại migration một lần trên clone đã chuyển đổi. Forecast/NLP không được retrain, chỉ đối chiếu đầu vào; chưa xác nhận chất lượng mới hoặc tính tươi. Phân quyền tầng ứng dụng chưa phải RLS; KPI bình quân và số vé có thể suy ra tổng doanh thu. Giao diện cũ vẫn tồn tại. Không có thử nghiệm can thiệp thực tế; trial là historical replay.

## Rollback guard (chỉ khi thực sự cần, trên clone)

Không cần rollback khi sử dụng portal. Nếu cần thay đổi dữ liệu nghiên cứu, trước hết tạo backup mới và dừng app/ETL. Dùng Query Tool trên `cinema_dw_migration_test`:

```sql
BEGIN;
DO $$ BEGIN IF current_database() <> 'cinema_dw_migration_test' THEN RAISE EXCEPTION 'Wrong DB'; END IF; END $$;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON staging.ticket;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON staging.fnb;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON cinema_dw.fact_ticket;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON cinema_dw.fact_fnb;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON cinema_dw.fact_showtime_summary;
DROP TRIGGER IF EXISTS ops_v2_no_truncate ON cinema_dw.fact_daily_cinema_summary;
DROP FUNCTION IF EXISTS cinema_dw.ops_v2_reject_truncate();
COMMIT;
```

Không sử dụng rollback để chạy ETL V1 trên clone. Nếu có nhu cầu tái sinh dataset, dùng clone mới, preflight và migration được phê duyệt.
