# Cinema Analytics — Hệ thống hợp nhất V1/V2 (nghiên cứu cục bộ)

## Cài đặt

Gói này chứa toàn bộ các file mới/thay đổi, không phải một bản sao toàn bộ repository. Yêu cầu source Phase 11 đã triển khai (Gói A, B, C và quản trị tài khoản), các trang V1 gốc, Python virtual environment và Streamlit >= 1.36. Sao lưu file đang có hoặc kiểm tra git diff trước khi chép đè. Không xóa các trang cũ.

Dừng các Streamlit đang chạy ở 8501/8502. Giải nén ZIP vào thư mục gốc CINEMA_PROJECT. Chạy duy nhất:

```powershell
python scripts/run_cinema.py
```

Mở http://127.0.0.1:8501. Entrypoint chính là `app/main.py`; launcher chỉ đặt môi trường cho tiến trình con. Không đổi `.env`, không thay tên database, không chạy ETL. Database duy nhất cho ứng dụng là `cinema_dw_migration_test`. Launcher không thay đổi biến môi trường của PowerShell hoặc thiết lập test DB. Không chạy trực tiếp `streamlit run app/main.py` vì thiếu cấu hình nghiên cứu cô lập; `app/operations_portal.py` chỉ còn là thư viện chức năng, khi mở trực tiếp sẽ hiển thị hướng dẫn launcher.

Nếu thiếu Streamlit >= 1.36, cập nhật trong virtualenv (`python -m pip install "streamlit>=1.36"`). Nếu báo thiếu bảng/view, phải hoàn tất script setup tương ứng đã bàn giao trước đó. Không tự tạo lại fact hoặc tự động sửa dữ liệu. Thiếu `ops_recommendation_trial`: kiểm tra Gói B và chạy `python scripts/setup_operations_tracking.py`. Thiếu `vw_ops_*`: kiểm tra setup Operations Analytics. Thiếu `ops_supervisor_access`: kiểm tra setup Portal đã bàn giao. Không chạy ETL cũ để xử lý lỗi này.

## Tài khoản

Đăng nhập bằng tài khoản đã có trên bản sao V2. Mọi tài khoản đang hoạt động và xác thực đúng mật khẩu đều có toàn quyền trên ứng dụng nghiên cứu, gồm doanh thu, báo cáo, đồng bộ review và tạo người dùng. Không phân quyền theo role hay rạp. Tài khoản bị khóa vẫn không đăng nhập được; tài khoản được kiểm tra lại trên mỗi rerun trước khi đăng ký các trang. Sau 8 giờ phiên cũ hết hạn theo module auth V1. Đăng xuất xóa session state. Tài khoản demo không được bật.

Không thay đổi role của các tài khoản có sẵn trong PostgreSQL. Ứng dụng chuyển danh tính đã xác thực sang hợp đồng MANAGER trong session để tương thích với các hàm V1; giữ nguyên user_id thật để ghi lịch sử. Tạo mới trong Quản lý tài khoản chỉ cần tên đăng nhập và mật khẩu mới, xác nhận bằng mật khẩu của người đang đăng nhập. Lưu role MANAGER trong app_user để đáp ứng ràng buộc schema cũ; role không có ý nghĩa phân quyền trong chế độ nghiên cứu này. Không tự nâng quyền ở database gốc. Các hàm cấp quyền trước đây vẫn có hành vi cũ khi chạy ngoài launcher, phục vụ tương thích module và các unit test cũ. Không chia sẻ ứng dụng ra mạng: mọi tài khoản có quyền rộng như nhau; đây không phải chế độ vận hành thật.

## Chức năng

16 trang trong cùng navigation registry, cùng giao diện theme V1. Trang chủ dùng giao dịch V2 chuẩn hóa. Revenue: doanh thu V2, RFM gốc, Forecasting gốc, What-if V2, DSS lịch sử V2. Operations: phân tích KPI/F&B, khuyến nghị, Outcome Tracking, báo cáo cuối ngày gốc. Reviews: trang gốc có đồng bộ Google Maps và trang phân tích chủ đề V2. Quản trị: danh sách và tạo tài khoản. Nghiên cứu: NLP Evaluation, UI Library, ba trang đối chiếu KPI/What-if/DSS V1. Thư viện UI giữ 11 nhóm minh họa (dữ liệu ví dụ đã rút gọn), sửa liên kết về trang chủ mới. Các trang V1 không viết lại toàn bộ và vẫn có những nhãn thuật ngữ Manager trong biểu mẫu cũ; kiểm tra role ở tầng hàm được thỏa bằng session tương thích, không hạn chế người đăng nhập.

Các trang đối chiếu V1 vẫn sử dụng công thức gốc, trên cùng database V2; chúng được gắn cảnh báo, không phải KPI chuẩn V2. Không suy diễn occupancy khi chưa kiểm chứng lịch chiếu. SPP V2 dựa trên số vé sạch, không phải số lượt khách thực tế đã soát vé. RFM đã cập nhật theo gói ML Sync trước đây; dự báo chỉ được coi là hợp lệ khi dữ liệu nguồn còn mới. Báo cáo cuối ngày và đồng bộ Google Maps là thao tác ghi có xác nhận trên clone; có thể làm thay đổi fingerprint checkpoint nghiên cứu. Không trộn dữ liệu báo cáo nhập tay vào KPI giao dịch V2. Outcome Tracking vẫn là replay lịch sử, không chứng minh nhân quả. Không chạy lại script final acceptance cũ sau khi có thay đổi dữ liệu thực tế mà không xem xét điều kiện fingerprint cố định.

## Kiểm thử và giới hạn

Đã compile toàn bộ file Python của gói và chạy 36 unit test tập trung: 13 kiểm thử mới, 8 test portal access cũ, 15 test quản lý tài khoản cũ (ngoài launcher). Đây không phải full regression. Chưa chạy Streamlit/PostgreSQL tích hợp vì môi trường tạo gói không có Streamlit và không truy cập được PostgreSQL trên máy người dùng. Source V1 được rà soát từ commit 6b9d5ff, source V2 từ các ZIP bàn giao; các thay đổi local ngoài các phiên bản này chưa được xác minh. Các AppTest cũ chèn session Manager/Staff giả hoặc mong ẩn chức năng sẽ cần cập nhật vì main mới chỉ chấp nhận phiên đăng nhập thực và navigation mới. Không sử dụng các test cũ đó để khẳng định đã nghiệm thu bản hợp nhất.

Kiểm tra một lượt bằng giao diện: đăng nhập bằng tài khoản cũ bất kỳ, mở các nhóm Revenue, Operations, Reviews, quản trị và nghiên cứu; chọn rạp khác; thử mở báo cáo cuối ngày và thư viện UI. Chỉ tạo tài khoản hoặc đồng bộ review khi muốn ghi dữ liệu. Nếu lỗi, gửi traceback Terminal cùng tên trang; không chạy lại full pytest/ETL ngay.

## Rollback

Dừng launcher; khôi phục các file đã ghi đè từ backup hoặc commit trước đó. Không có DDL/migration tự động trong gói. Dữ liệu đã ghi thông qua chức năng báo cáo/tạo tài khoản/review/trial vẫn tồn tại trong clone; rollback source không xóa các bản ghi này. Database gốc `cinema_dw` không được chuyển đổi.
