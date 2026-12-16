# Cinema Analytics V2 — Cổng thống nhất và quản trị người dùng

Gói cập nhật sau Package B/C, dùng nguyên bản đầy đủ của `app/operations_portal.py` từ Package B và `app/operations_portal_access.py` từ gói Portal. Không sửa các module phân tích, ML, tracking hay bảng fact. Database duy nhất của cổng V2 vẫn là `cinema_dw_migration_test`.

## Triển khai

1. Sao lưu hai file sẽ ghi đè, giải nén ZIP vào gốc dự án.
2. Dừng Streamlit cũ. Chạy `python -m streamlit run app/operations_portal.py --server.address 127.0.0.1 --server.port 8502`.
3. Đăng nhập Manager đã có trên database V2. Chọn Quản trị hệ thống; tạo một tài khoản Staff hoặc Supervisor. Đăng xuất, đăng nhập tài khoản mới, kiểm tra menu và phạm vi rạp. Không cần chạy lại toàn bộ pytest.

Yêu cầu Streamlit >=1.36 (`st.navigation`, `st.Page`); nếu phiên bản cũ, ứng dụng dừng an toàn. Chỉ đăng ký trang portal, không tự khám phá các trang V1 trong `app/pages`. Cổng V1 (`app/main.py`) giữ nguyên để rollback; không chạy song song trong sử dụng V2. Các trang V1 chưa chuyển như nhập báo cáo cuối ngày, nghiên cứu NLP và đồng bộ Google Maps vẫn chưa được tích hợp. Không đặt DB_NAME về clone cho app V1 một cách tùy tiện.

## Quyền

Manager: Revenue, Operations, Reviews, Users. Supervisor: Operations và Reviews của rạp phân công. Staff: Reviews của rạp phân công. Tạo Supervisor là thao tác nguyên tử: insert STAFF + grant vào ops_supervisor_access. Không ghi đè username, không sửa tài khoản cũ. Mật khẩu được bcrypt, yêu cầu xác thực lại Manager và kiểm tra tài khoản sống tại transaction. Không xuất password hash ra bảng danh sách. Không cần thêm bảng/schema mới vì tái sử dụng app_user và ops_supervisor_access.

## Phạm vi và giới hạn

Quản trị hiện chỉ hỗ trợ tạo mới và danh sách. Chưa có reset/đổi vai trò/khóa, audit log chuyên biệt, giới hạn thử mật khẩu, DB RLS. Quyền Manager có thể tạo Manager khác có toàn quyền. Giữ localhost. Không có chuyển database chính. Gói này không chạy PostgreSQL hoặc Streamlit tại môi trường tạo ZIP. Unit tests chỉ kiểm tra validation/authorization trước DB; nghiệm thu đăng nhập thực tế cần thực hiện trên máy dự án.

Rollback: khôi phục hai file đã sao lưu, xóa file module mới nếu muốn. Tài khoản tạo thành công vẫn tồn tại trong DB; không tự xóa dữ liệu.
