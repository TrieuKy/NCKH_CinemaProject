# TỪ ĐIỂN CHỈ SỐ DOANH THU & HIỆU QUẢ VẬN HÀNH (KPI DICTIONARY)

**Dự án:** Hệ thống phân tích hành vi khách hàng và hỗ trợ quyết định vận hành rạp phim  
**Mã tài liệu:** `NCKH-CINEMA-DOC-KPI-01`  
**Phiên bản:** 2.0 (Chuẩn hóa Task 5)  
**Trạng thái:** Chính thức nghiệm thu  

---

## 1. Giới thiệu & Nguyên tắc chung

Tài liệu này định nghĩa chuẩn mực toàn bộ các chỉ số đo lường hiệu quả hoạt động (Key Performance Indicators - KPIs) được cài đặt và vận hành trong hệ thống Data Warehouse (`cinema_dw`), các Views (`03_views.sql`), tầng tóm lược (`fact_showtime_summary`, `fact_daily_cinema_summary`), mô hình RFM (`core/rfm.py`) và mô hình dự báo nhu cầu (`core/forecast.py`).

### 1.1. Nguyên tắc Raw, Clean & Hybrid
Nhằm phục vụ cả hai mục đích: (1) Phân tích vận hành chính xác và (2) Phát hiện / cảnh báo gian lận bất thường, hệ thống phân loại toàn bộ chỉ số thành 3 nhóm xử lý:
1. **Chỉ sử dụng dữ liệu sạch (Clean Data Only):** Áp dụng bắt buộc điều kiện `is_anomaly = 0` trên toàn bộ các thành phần cấu thành (cả tử số và mẫu số). Mọi KPI phục vụ báo cáo quản trị cấp cao, phân khúc hội viên RFM (`core/rfm.py`) và huấn luyện dự báo (`core/forecast.py`) thuộc nhóm này (ví dụ: `ticket_revenue_clean`, `ticket_qty_clean`, `atp_clean`, `occupancy_clean`, `fnb_revenue_clean`).
2. **Sử dụng toàn bộ giao dịch (Raw Data / All Transactions):** Sử dụng toàn bộ các bản ghi giao dịch phát sinh từ nguồn mà không áp dụng bộ lọc `is_anomaly = 0` (ví dụ: `ticket_txn_count`, `fnb_txn_count`, `combo_txn_count`, `attach_rate`, `combo_attach_rate`, `occupancy_raw`). **Tuyệt đối không gắn nhãn "Clean" cho nhóm chỉ số này.**
3. **Chỉ số kết hợp (Hybrid Metrics):** Kết hợp giữa tử số dữ liệu sạch với mẫu số là tổng giao dịch thô (ví dụ: `spp_clean = fnb_revenue_clean / ticket_txn_count`). Dù tên cột mang hậu tố `_clean` để chỉ thành phần doanh thu F&B đã làm sạch, mẫu số giao dịch vé vẫn bao gồm toàn bộ giao dịch thô.

### 1.2. Nguyên tắc Grain & Tránh Double Counting
- `fact_ticket`: Một dòng = Một giao dịch vé (`txn_id` là duy nhất). Số vé thực tế là `qty` (1–4 vé).
- `fact_fnb`: Một dòng = Một dòng sản phẩm F&B trong giao dịch (`fnb_line_id` duy nhất).
- **Cấm JOIN trực tiếp 1-N giữa `fact_ticket` và `fact_fnb`** trong câu lệnh tính tổng doanh thu/số lượng để tránh nhân bản số dòng (Cartesian fan-out). Phải aggregate riêng từng bảng theo grain mong muốn trước khi ghép (`JOIN`).

---

## 2. Danh mục Chỉ số Chi tiết

### 2.1. Giao dịch vé & Số vé bán (Ticket Transactions & Tickets Sold)

#### KPI 01: Số giao dịch vé (Ticket Transactions)
- **Tên kỹ thuật:** `ticket_txn_count` / `ticket_txns` / `total_txns`
- **Mục đích nghiệp vụ:** Đo lường lưu lượng khách hàng thực hiện thanh toán vé tại quầy (POS) hoặc qua ứng dụng (APP/WEB).
- **Grain:** Ngày × Rạp (`fact_daily_cinema_summary`), Ngày × Rạp × Khung giờ (`vw_fnb_attach`), Suất chiếu (`vw_anomaly_showtime`).
- **Công thức SQL:**
  ```sql
  COUNT(DISTINCT txn_id)
  -- Hoặc COUNT(*) trên fact_ticket do txn_id đã có UNIQUE constraint
  ```
- **Đơn vị đo:** Giao dịch (Transactions).
- **Nguồn dữ liệu:** `cinema_dw.fact_ticket (txn_id)`.
- **Quy tắc Raw/Clean & Phân loại:**
  - **Sử dụng toàn bộ giao dịch (Raw):** Trong các view tổng hợp như `vw_fnb_attach` và bảng `fact_daily_cinema_summary`, `ticket_txn_count` được tính bằng `COUNT(DISTINCT txn_id)` trên toàn bộ bảng `fact_ticket` (không lọc `is_anomaly = 0`) nhằm phản ánh tổng số lượt thanh toán phát sinh trên hệ thống.
  - Phân loại: **Nhóm 2 — Sử dụng toàn bộ giao dịch (Raw).**
- **Xử lý mẫu số = 0:** Không áp dụng (chỉ số đếm).
- **Hạn chế & Lưu ý:** Không được nhầm lẫn số giao dịch với tổng số vé bán ra (`Tickets Sold`). Một giao dịch gia đình/nhóm có thể mua từ 2 đến 4 vé.

---

#### KPI 02: Tổng số vé bán ra (Tickets Sold)
- **Tên kỹ thuật:** `ticket_qty_raw`, `ticket_qty_clean`, `tickets_sold`, `tickets_sold_clean`
- **Mục đích nghiệp vụ:** Đo lường tổng số lượng người xem / ghế xem phim thực tế được bán ra.
- **Grain:** Ngày × Rạp (`vw_daily_kpi`), Suất chiếu (`fact_showtime_summary`, `vw_showtime_occupancy`).
- **Công thức SQL:**
  ```sql
  -- Raw:
  SUM(qty) AS ticket_qty_raw
  -- Clean:
  SUM(CASE WHEN is_anomaly = 0 THEN qty ELSE 0 END) AS ticket_qty_clean
  ```
- **Đơn vị đo:** Vé (Tickets / Seats).
- **Nguồn dữ liệu:** `cinema_dw.fact_ticket (qty)`.
- **Quy tắc Raw/Clean:** Bắt buộc phân tách cờ `is_anomaly = 0` để loại bỏ các trường hợp `qty_spike` (ghế ảo vượt công suất phòng).
- **Hạn chế & Lưu ý:** `COUNT(*)` đếm số dòng (tức số giao dịch), tuyệt đối không dùng `COUNT(*)` để tính số vé bán ra.

---

### 2.2. Doanh thu vé & Giá vé trung bình (Ticket Revenue & ATP)

#### KPI 03: Doanh thu vé (Ticket Revenue)
- **Tên kỹ thuật:** `ticket_revenue_raw`, `ticket_revenue_clean`, `ticket_revenue`
- **Mục đích nghiệp vụ:** Đo lường tổng số tiền thực thu sau khi đã trừ toàn bộ chiết khấu/khuyến mãi từ hoạt động bán vé xem phim.
- **Grain:** Ngày × Rạp (`vw_daily_kpi`), Suất chiếu (`fact_showtime_summary`, `vw_anomaly_showtime`).
- **Công thức SQL:**
  ```sql
  -- Raw:
  SUM(net_amount) AS ticket_revenue_raw
  -- Clean:
  SUM(CASE WHEN is_anomaly = 0 THEN net_amount ELSE 0 END) AS ticket_revenue_clean
  ```
- **Đơn vị đo:** VNĐ (Việt Nam Đồng).
- **Nguồn dữ liệu:** `cinema_dw.fact_ticket (net_amount)`.
- **Quan hệ công thức dòng:**
  $$\text{net\_amount} = (\text{list\_price} - \text{per\_ticket\_discount}) \times \text{qty} = \text{per\_ticket\_paid} \times \text{qty}$$
- **Hạn chế & Lưu ý:** `net_amount` phản ánh số tiền khách trả, không phải `list_price`. Với dòng bất thường `price_zero`, `net_amount = 0`.

---

#### KPI 04: Giá vé trung bình (Average Ticket Price - ATP)
- **Tên kỹ thuật:** `atp_clean`
- **Mục đích nghiệp vụ:** Đánh giá mức giá thực thu bình quân trên mỗi vé bán ra sau khuyến mãi, hỗ trợ định giá và phân tích độ co giãn nhu cầu.
- **Grain:** Ngày × Rạp (`vw_daily_kpi`).
- **Công thức SQL:**
  ```sql
  CASE 
      WHEN t.ticket_qty_clean > 0 THEN t.ticket_revenue_clean / t.ticket_qty_clean 
      ELSE 0 
  END AS atp_clean
  ```
- **Đơn vị đo:** VNĐ / Vé (VNĐ/ticket).
- **Nguồn dữ liệu:** `cinema_dw.fact_ticket`.
- **Quy tắc Raw/Clean:** Chỉ tính trên tập dữ liệu sạch (`ticket_revenue_clean` và `ticket_qty_clean`).
- **Xử lý mẫu số = 0:** Bắt buộc bọc điều kiện `CASE WHEN ticket_qty_clean > 0 ... ELSE 0 END`.
- **Hạn chế & Lưu ý:** Mẫu số là **tổng số vé sạch (`ticket_qty_clean`)**, KHÔNG PHẢI tổng số giao dịch. Chia cho số giao dịch sẽ cho ra giá trị giỏ vé bình quân (Ticket Basket Size), không phải ATP.

---

### 2.3. Tỷ lệ lấp đầy phòng chiếu (Showtime Occupancy)

#### KPI 05: Tỷ lệ lấp đầy suất chiếu sạch (Occupancy Clean)
- **Tên kỹ thuật:** `occupancy_clean`
- **Mục đích nghiệp vụ:** Đo lường mức độ khai thác công suất ghế của từng suất chiếu thực tế, làm căn cứ xếp lịch chiếu và phân nhóm suất chiếu (Thấp điểm, Bình thường, Tốt).
- **Grain:** Suất chiếu = `date_key` × `time_key` × `cinema_key` × `room_key` × `movie_key`.
- **Công thức SQL:**
  ```sql
  (s.qty_clean::NUMERIC / dr.capacity) AS occupancy_clean
  ```
  *(Đề xuất cải tiến an toàn: `s.qty_clean::NUMERIC / NULLIF(dr.capacity, 0)`)*.
- **Đơn vị đo:** Tỷ lệ phần trăm / Thập phân ($0.0 \rightarrow 1.0$).
- **Nguồn dữ liệu:** `fact_ticket (qty)` tổng hợp, kết hợp `dim_room (capacity)`.
- **Quy tắc Raw/Clean:**
  - `occupancy_clean`: Sử dụng `qty_clean` (`is_anomaly = 0`). Giá trị luôn trong khoảng $[0.0, 1.0]$.
  - `occupancy_raw`: Sử dụng `qty_raw`. Có thể vượt $1.0$ ($>100\%$) do lỗi `qty_spike`.
- **Phân loại nhu cầu (`demand_group`):**
  - Thấp điểm: $\text{occupancy\_clean} < 0.30$ ($<30\%$)
  - Bình thường: $0.30 \le \text{occupancy\_clean} < 0.70$
  - Tốt / Giờ vàng: $\text{occupancy\_clean} \ge 0.70$ ($\ge 70\%$)
- **Hạn chế & Lưu ý:** Grain tính toán bắt buộc phải ở cấp **Suất chiếu (Showtime)**. Tuyệt đối không cộng gộp trực tiếp `occupancy` của nhiều suất bằng hàm `AVG()` mà không gia quyền theo sức chứa phòng (`dr.capacity`).

---

### 2.4. Doanh thu & Chỉ số gắn kèm Bắp nước (F&B Metrics)

#### KPI 06: Doanh thu F&B (F&B Revenue)
- **Tên kỹ thuật:** `fnb_revenue_raw`, `fnb_revenue_clean`, `fnb_revenue`
- **Mục đích nghiệp vụ:** Đo lường tổng doanh thu từ dịch vụ ăn uống kèm theo (bắp, nước, snack, combo).
- **Grain:** Ngày × Rạp (`vw_daily_kpi`, `fact_daily_cinema_summary`), Ngày × Rạp × Khung giờ (`vw_fnb_attach`).
- **Công thức SQL:**
  ```sql
  -- Raw:
  SUM(line_amount) AS fnb_revenue_raw
  -- Clean:
  SUM(CASE WHEN is_anomaly = 0 THEN line_amount ELSE 0 END) AS fnb_revenue_clean
  ```
- **Đơn vị đo:** VNĐ.
- **Nguồn dữ liệu:** `cinema_dw.fact_fnb (line_amount)`.
- **Quan hệ công thức dòng:** $\text{line\_amount} = \text{qty} \times \text{unit\_price}$.

---

#### KPI 07: Tỷ lệ gắn kèm F&B (F&B Attach Rate)
- **Tên kỹ thuật:** `attach_rate`
- **Mục đích nghiệp vụ:** Đánh giá hiệu quả bán chéo (cross-selling) F&B trên các khách hàng mua vé xem phim.
- **Grain:** Ngày × Rạp × Khung giờ (`vw_fnb_attach`).
- **Công thức SQL:**
  ```sql
  CASE 
      WHEN t.ticket_txn_count > 0 THEN COALESCE(f.fnb_txn_count, 0)::NUMERIC / t.ticket_txn_count 
      ELSE 0 
  END AS attach_rate
  ```
  Trong đó:
  - `ticket_txn_count`: `COUNT(DISTINCT txn_id)` từ `fact_ticket` (toàn bộ giao dịch thô).
  - `fnb_txn_count`: `COUNT(DISTINCT txn_id)` từ `fact_fnb` (toàn bộ giao dịch thô).
- **Đơn vị đo:** Tỷ lệ phần trăm ($0.0 \rightarrow 1.0$).
- **Quy tắc Raw/Clean & Phân loại:**
  - **Sử dụng toàn bộ giao dịch (Raw):** Cả tử số (`fnb_txn_count`) và mẫu số (`ticket_txn_count`) đều lấy toàn bộ giao dịch phát sinh từ hai bảng fact mà KHÔNG lọc điều kiện `is_anomaly = 0`.
  - Phân loại: **Nhóm 2 — Sử dụng toàn bộ giao dịch (Raw).** Tuyệt đối không gắn nhãn "Clean" cho chỉ số này.
- **Xử lý mẫu số = 0:** Kiểm tra `t.ticket_txn_count > 0`.
- **Hạn chế & Lưu ý:** Tỷ lệ này đo lường trên cấp **Giao dịch (Transaction)**. Vì một giao dịch mua F&B có cùng `txn_id` với giao dịch vé, chỉ số thể hiện tỷ lệ % giao dịch vé có mua kèm F&B.

---

#### KPI 08: Tỷ lệ gắn kèm Combo (Combo Attach Rate)
- **Tên kỹ thuật:** `combo_attach_rate`
- **Mục đích nghiệp vụ:** Đo lường tỷ lệ các giao dịch mua vé có lựa chọn sản phẩm gói combo (bắp + nước), là nhóm hàng mang lại biên lợi nhuận cao.
- **Grain:** Ngày × Rạp × Khung giờ (`vw_fnb_attach`).
- **Công thức SQL:**
  ```sql
  CASE 
      WHEN t.ticket_txn_count > 0 THEN COALESCE(f.combo_txn_count, 0)::NUMERIC / t.ticket_txn_count 
      ELSE 0 
  END AS combo_attach_rate
  ```
  Trong đó:
  - `ticket_txn_count`: `COUNT(DISTINCT txn_id)` từ `fact_ticket` (toàn bộ giao dịch thô).
  - `combo_txn_count`: `COUNT(DISTINCT CASE WHEN p.is_combo THEN f.txn_id END)` với `p` là `dim_product` (toàn bộ giao dịch thô có combo).
- **Đơn vị đo:** Tỷ lệ phần trăm ($0.0 \rightarrow 1.0$).
- **Quy tắc Raw/Clean & Phân loại:**
  - **Sử dụng toàn bộ giao dịch (Raw):** Cả tử số (`combo_txn_count`) và mẫu số (`ticket_txn_count`) đều lấy toàn bộ giao dịch từ hai bảng fact mà KHÔNG lọc điều kiện `is_anomaly = 0`.
  - Phân loại: **Nhóm 2 — Sử dụng toàn bộ giao dịch (Raw).** Tuyệt đối không gắn nhãn "Clean" cho chỉ số này.
- **Xử lý mẫu số = 0:** Kiểm tra `t.ticket_txn_count > 0`.

---

#### KPI 09: Mức chi tiêu F&B trên mỗi giao dịch vé (spp_clean — F&B Spend Per Ticket Transaction)
- **Tên kỹ thuật:** `spp_clean` (trong view `vw_fnb_attach`)
- **Mục đích nghiệp vụ:** Đo lường mức doanh thu F&B sạch bình quân thu được trên mỗi giao dịch mua vé xem phim.
- **Grain:** Ngày × Rạp × Khung giờ (`vw_fnb_attach`).
- **Công thức SQL triển khai thực tế:**
  ```sql
  CASE 
      WHEN t.ticket_txn_count > 0 THEN COALESCE(f.fnb_revenue_clean, 0)::NUMERIC / t.ticket_txn_count 
      ELSE 0 
  END AS spp_clean
  ```
- **Đơn vị đo:** VNĐ / Giao dịch vé (VNĐ/ticket transaction).
- **Nguồn dữ liệu:** `fact_fnb (line_amount)`, `fact_ticket (txn_id)`.
- **Quy tắc Raw/Clean & Phân loại:**
  - **Chỉ số kết hợp (Hybrid Metric):**
    * **Tử số:** `fnb_revenue_clean` là doanh thu F&B sạch đã lọc `is_anomaly = 0`.
    * **Mẫu số:** `ticket_txn_count` là tổng giao dịch vé thô (`COUNT(DISTINCT txn_id)`), KHÔNG lọc `is_anomaly = 0`.
  - Phân loại: **Nhóm 3 — Kết hợp mẫu số giao dịch raw với doanh thu F&B clean.**
  - > [!IMPORTANT] LƯU Ý BẢN CHẤT CLEAN CỦA SPP_CLEAN:
    > Dù tên cột trong mã nguồn mang hậu tố `_clean`, chỉ số này KHÔNG PHẢI chỉ số thuần sạch (Pure Clean) do mẫu số vẫn chứa toàn bộ các giao dịch vé thô. Khi lập báo cáo tài chính hoặc phân tích chuyên sâu, chuyên viên dữ liệu cần ghi chú rõ đặc tính kết hợp này.
- **> [!WARNING] CẢNH BÁO NGUY CƠ HIỂU NHẦM NGHIỆP VỤ (SPP vs SPT):**
  - Trong thuật ngữ điện ảnh chuẩn quốc tế, **SPP (Spend Per Patron)** có mẫu số là **tổng số khách / số vé bán ra (`SUM(qty)`)**.
  - Tuy nhiên, trong mã nguồn `sql/03_views.sql` (L130, chú thích L141), mẫu số được sử dụng là **`ticket_txn_count` (tổng số giao dịch vé)** với lý do: *"Khách vãng lai GUEST chiếm 70% không định danh cá nhân, hệ thống chọn số giao dịch vé làm mẫu số chuẩn"*.
  - Do đó, về bản chất nghiệp vụ, chỉ số `spp_clean` hiện hành là **Spend Per Ticket Transaction (SPT)** chứ **KHÔNG PHẢI Spend Per Patron (SPP)**. Với quy mô nhóm khách 1–4 vé/giao dịch, giá trị `spp_clean` sẽ cao hơn chi tiêu trên từng đầu người thực tế.
  - Khi viết báo cáo NCKH hoặc tài liệu quản trị, bắt buộc ghi chú rõ định nghĩa này.

---

### 2.5. Chỉ số Phát hiện Bất thường & Kiểm soát Chất lượng (Anomaly Metrics)

#### KPI 10: Tỷ lệ giao dịch bất thường theo suất (Anomaly Transaction Rate)
- **Tên kỹ thuật:** `anom_txn_rate_pct`
- **Mục đích nghiệp vụ:** Xác định mức độ nhiễm bẩn dữ liệu hoặc gian lận trên từng suất chiếu để kích hoạt quy trình kiểm soát (QC Alert).
- **Grain:** Suất chiếu (`vw_anomaly_showtime`).
- **Công thức SQL:**
  ```sql
  ROUND((s.anom_txns::NUMERIC / NULLIF(s.total_txns, 0)) * 100, 2) AS anom_txn_rate_pct
  ```
- **Đơn vị đo:** Tỷ lệ phần trăm (%).
- **Xử lý mẫu số = 0:** Sử dụng `NULLIF(s.total_txns, 0)`.
- **Cờ cảnh báo:** `is_anomaly_showtime = (has_anomaly = 1)`.

---

## 3. Tổng hợp Bảng Đối chiếu Chỉ số

| Mã KPI | Tên chỉ số | Tên cột SQL | Grain | Tử số | Mẫu số | Bảo vệ mẫu số = 0 | Nhóm phân loại Raw vs Clean |
|:---|:---|:---|:---|:---|:---|:---:|:---|
| **KPI-01** | Ticket Transactions | `ticket_txn_count` | Ngày × Rạp × Giờ | `COUNT(DISTINCT txn_id)` | N/A | Không | **Nhóm 2: Toàn bộ giao dịch (Raw)** |
| **KPI-02** | Tickets Sold | `ticket_qty_clean` | Ngày × Rạp / Suất | `SUM(qty)` | N/A | Không | **Nhóm 1: Dữ liệu sạch (`is_anomaly = 0`)** |
| **KPI-03** | Ticket Revenue | `ticket_revenue_clean` | Ngày × Rạp / Suất | `SUM(net_amount)` | N/A | Không | **Nhóm 1: Dữ liệu sạch (`is_anomaly = 0`)** |
| **KPI-04** | Average Ticket Price | `atp_clean` | Ngày × Rạp | `ticket_revenue_clean` | `ticket_qty_clean` | `CASE > 0` | **Nhóm 1: Dữ liệu sạch** |
| **KPI-05** | Showtime Occupancy | `occupancy_clean` | Suất chiếu | `SUM(qty_clean)` | `dr.capacity` | Cần `NULLIF` | **Nhóm 1: Sạch** (`occupancy_raw` là Nhóm 2) |
| **KPI-06** | F&B Revenue | `fnb_revenue_clean` | Ngày × Rạp × Giờ | `SUM(line_amount)` | N/A | Không | **Nhóm 1: Dữ liệu sạch (`is_anomaly = 0`)** |
| **KPI-07** | F&B Attach Rate | `attach_rate` | Ngày × Rạp × Giờ | `fnb_txn_count` (Raw) | `ticket_txn_count` (Raw) | `CASE > 0` | **Nhóm 2: Toàn bộ giao dịch (Raw)** |
| **KPI-08** | Combo Attach Rate | `combo_attach_rate` | Ngày × Rạp × Giờ | `combo_txn_count` (Raw) | `ticket_txn_count` (Raw) | `CASE > 0` | **Nhóm 2: Toàn bộ giao dịch (Raw)** |
| **KPI-09** | F&B Spend / Txn | `spp_clean` | Ngày × Rạp × Giờ | `fnb_revenue_clean` (Clean) | `ticket_txn_count` (Raw) | `CASE > 0` | **Nhóm 3: Kết hợp (Tử sạch / Mẫu thô)** |
| **KPI-10** | Anomaly Rate | `anom_txn_rate_pct` | Suất chiếu | `anom_txns` | `total_txns` | `NULLIF` | Phân tích bất thường |

---

## 4. Backlog Đề xuất Cải tiến Nghiệp vụ Phiên bản Sau

Theo đúng thỏa thuận nghiệm thu Data Contract của Task 5.1, hệ thống **không thay đổi code SQL hoặc sửa đổi công thức hiện hành**. Tuy nhiên, để hệ thống hoàn thiện hơn trong các giai đoạn phát triển tiếp theo, nhóm nghiên cứu ghi nhận các hạng mục sau vào Product Backlog:

1. **Chuẩn hóa các chỉ số tỷ lệ F&B thuần Clean:**
   - Tạo thêm cột `attach_rate_clean = fnb_txn_count_clean / ticket_txn_count_clean` trong đó cả hai thành phần đều lọc `is_anomaly = 0`.
   - Tạo thêm cột `combo_attach_rate_clean = combo_txn_count_clean / ticket_txn_count_clean`.
   - Tạo thêm cột `spp_pure_clean = fnb_revenue_clean / ticket_txn_count_clean`.
2. **Bổ sung chỉ số Spend Per Patron (SPP) chuẩn quốc tế:**
   - Tính toán `spp_per_seat = fnb_revenue_clean / ticket_qty_clean` (chia theo tổng số vé sạch bán ra thay vì số giao dịch vé), giúp ban quản lý đánh giá chính xác mức chi tiêu ẩm thực bình quân trên từng lượt khán giả vào rạp.
3. **Phòng vệ mẫu số 0 cho Occupancy:**
   - Nâng cấp công thức `(s.qty_clean::NUMERIC / dr.capacity)` thành `(s.qty_clean::NUMERIC / NULLIF(dr.capacity, 0))` trong `sql/03_views.sql` nhằm phòng vệ trường hợp phòng chiếu chưa cấu hình sức chứa.

---

## 5. Chuẩn hóa Nghiệp vụ V2 (Task H & H.2)

Tầng view V2 (`sql/10_ticket_business_v2.sql`) và tầng kiểm soát giao dịch (`core/ticket_audit.py`) tách biệt hoàn toàn khỏi nhãn tổng hợp `is_anomaly` / `anomaly_type`, chỉ sử dụng các đặc trưng quan sát được:

1. **Quy tắc phân loại vé quan sát được (`core/ticket_audit.py`, `vw_ops_daily_kpi_v2`):**
   - **Sai dữ liệu cấu trúc (`CONFIRMED_DATA_ERROR`):** `qty <= 0 OR list_price < 0 OR net_amount < 0 OR qty > capacity`.
   - **Vé 0đ:** `net_amount = 0 AND list_price > 0` (tách thành `VALID_PROMOTION`, `DISCOUNT_MATH_MATCHED`, hoặc `NEEDS_REVIEW` tùy mức giảm giá và chứng từ).
   - **Lệch doanh thu:** `ABS(net_amount - (list_price * qty - discount_amount)) > 100`.
   - **Nhóm vé đoàn:** `qty >= 10` (`GROUP_QTY_THRESHOLD = 10`) và `qty <= capacity`.
   - Nhãn `is_anomaly` / `anomaly_type` chỉ được giữ trong hàm đánh giá riêng `evaluate_rules_vs_synthetic_labels` để đo Precision / Recall.
2. **Lọc dòng F&B V2 (`vw_ops_fnb_line_v2`):**
   - Loại bỏ điều kiện `f.is_anomaly = 0`, thay bằng các điều kiện quan sát được: `f.qty > 0`, `f.line_amount >= 0`, `t.qty > 0`, `t.list_price >= 0`, `t.net_amount >= 0`, `t.qty <= r.capacity`, và khớp ngữ cảnh giao dịch (`date_key`, `time_key`, `cinema_key`, `customer_key`, `channel_key`).
3. **ATP hai biến thể (`vw_ops_daily_kpi_v2`):**
   - `atp = net_ticket_revenue / NULLIF(eligible_tickets, 0)`: Giá vé trung bình trên toàn bộ vé hợp lệ (bao gồm cả vé 0đ).
   - `atp_paid = net_ticket_revenue / NULLIF(paid_tickets, 0)`: Giá vé trung bình chỉ tính trên vé có thanh toán (`net_amount > 0`), giúp đánh giá đơn giá thực thu không bị pha loãng bởi vé 0đ.
4. **Chi tiêu bắp nước trên vé (`vw_ops_daily_kpi_v2`):**
   - `spp_proxy = fnb_revenue_net / NULLIF(eligible_tickets, 0)`: Chi tiêu bắp nước bình quân trên mỗi vé hợp lệ (VNĐ/vé).
   - `spt = fnb_revenue_net / NULLIF(eligible_ticket_txns, 0)`: Chi tiêu bắp nước bình quân trên mỗi giao dịch vé (VNĐ/giao dịch vé).
