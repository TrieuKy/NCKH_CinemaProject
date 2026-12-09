# Cổng phân tích V2: Revenue Intelligence & Cinema Operations Hub

## Phạm vi
Cổng tích hợp thử nghiệm chạy độc lập với `app/main.py`, trên `cinema_dw_migration_test` duy nhất. Dùng lại tám View V2, `core.operations`, `core.recommendations`, kết quả NLP và luật chủ đề hiện có. Không phải POS. Không ghi dữ liệu fact/summary, không đồng bộ đánh giá hoặc chạy lại ML. Database chính V1 và UI cũ được giữ nguyên. Các chức năng RFM, Forecasting, What-if, DSS cũ chưa được chuyển vào cổng này do dữ liệu V2 cần được kiểm định lại. Không dùng bản cổng thử nghiệm cho hệ thống thực tế/mạng công cộng.

## Quyền
- MANAGER: phân hệ Revenue (doanh thu sạch theo rạp/kỳ) và Operations (KPI, khuyến nghị, đánh giá).
- SUPERVISOR: KPI tổng hợp, hành vi F&B, khuyến nghị và đánh giá của đúng rạp được giao. Không truy vấn/chuyển sang Revenue.
- STAFF: chỉ đánh giá của đúng rạp.
- Để tương thích với ứng dụng cũ, SUPERVISOR là quyền logic trong cổng mới: tài khoản `app_user.role=STAFF` có bản ghi trong `cinema_dw.ops_supervisor_access`. Không sửa CHECK role hiện có, không cấp quyền Supervisor cho STAFF cũ tự động. `cinema_key` luôn lấy từ `app_user`, không lấy từ lựa chọn UI. Tài khoản mới chỉ tạo trên bản sao V2. Tài khoản MANAGER/STAFF đã có trong bản sao vẫn đăng nhập được nếu hoạt động và scope hợp lệ.
- Từng hàm đọc dữ liệu kiểm tra role/scope trước truy vấn; tham số cinema_key được bind vào SQL. Tài khoản được xác minh lại khi rerun; phiên 8 giờ. Đây là phân quyền tầng ứng dụng, chưa phải PostgreSQL RLS hoặc mô hình least-privilege production. Server vẫn dùng thông tin kết nối DB trong .env; không phát hành ra mạng.

## Chạy trên Windows PowerShell (tại root dự án)
Dừng preview cũ ở 8502 nếu chạy. Giải nén 6 file vào đúng thư mục. Tạo tài khoản Supervisor CN03:

```powershell
python scripts/setup_operations_portal.py --username supervisor_cn03 --cinema CN03
```
Nhập mật khẩu 2 lần (không hiện ký tự). Chỉ ghi vào database clone sau khi kiểm tra baseline 458804 giao dịch, 805664 vé sạch, 28964511000 F&B sạch và 241015 hóa đơn sạch. Không ghi đè username đã tồn tại. Nếu đã tạo thành công, không chạy lại với username cũ; có thể dùng `--check` để kiểm tra chỉ đọc.

```powershell
python -m streamlit run app/operations_portal.py --server.address 127.0.0.1 --server.port 8502
```
Mở http://localhost:8502. Đăng nhập Supervisor mới, xác nhận không có Revenue và không đổi rạp. Đăng xuất rồi dùng MANAGER đã có trong bản sao, xác nhận thấy hai phân hệ. STAFF chỉ có phản hồi. Không cần sửa .env. Không chạy app/main.py với DB_NAME trỏ tới clone để tránh dùng kết quả legacy chưa cập nhật. Không cần chạy pytest toàn suite sau gói này.

## Giới hạn khoa học
KPI chỉ dùng dữ liệu giao dịch sạch, không gồm MANUAL. Admits là proxy số vé sạch; Occupancy chưa xác minh đủ lịch chiếu. So sánh hai kỳ 7/14/28 ngày dựa trên cùng thứ và cờ lễ/cao điểm, chưa kiểm soát đầy đủ nhu cầu và phim. MKT/Movie chỉ đưa vào luật nếu hai kỳ có cùng lịch chương trình mô phỏng và người dùng xác nhận điều kiện; không có chứng cứ hiệu quả thực tế. NLP là kết quả có sẵn tại thời điểm sao lưu; không kết luận nguyên nhân từ phản hồi. Ngưỡng 10 đánh giá có nhãn và 70% bao phủ NLP là lựa chọn thử nghiệm. Tất cả các ngưỡng và mục tiêu cần được xác minh trong giai đoạn kiểm định. Không tự động thay đổi lịch chiếu, giá hay hoạt động tại rạp.
