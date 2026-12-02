# TASK 8 — SINGLE-ANNOTATOR NLP PRELIMINARY EVALUATION & RESEARCH REPORT

**Trạng thái hiện tại:** `TASK 8 — PRELIMINARY EVALUATION COMPLETED`  
**Evaluation Status:** `PRELIMINARY_EVALUATION` (`is_official_result = False`)  
**Gold Standard Status:** `OFFICIAL_NLP_GOLD_STANDARD_STATUS — PENDING_DUAL_ANNOTATION`  
**Baseline commit:** `093bf84279b34dd950566798814d976edd833b1c` (Task 12)

> **Tuyên bố minh bạch khoa học:** Kết quả trong báo cáo này được đánh giá trên bộ nhãn tham chiếu một người gán nhãn (**Single-Annotator Reference Labels** từ `ANN_01`, `n = 165`). Chưa có `ANN_02`, chưa có chỉ số đồng thuận liên người gán nhãn (Cohen's Kappa) và chưa có Gold Standard hai người được xác nhận. Do đó, đây là **kết quả sơ bộ (`is_official_result = False`)**, tuyệt đối không trình bày như Gold Standard hai người hoặc kết quả nghiệm thu chính thức cuối cùng.

---

## 1. Research Objective

Đánh giá khả năng phân tích cảm xúc (`sentiment_from_text()`) và phân loại chủ đề đa nhãn (`extract_topics()`) của mô hình NLP hiện hành (`reviews/nlp.py`) trên nội dung văn bản review Google Maps thực tế tại hệ thống rạp, đồng thời phân tích các dạng lỗi đặc trưng và xác lập giới hạn khoa học cho giai đoạn đánh giá một người gán nhãn.

---

## 2. Environment & Model Verification

Kiểm tra trực tiếp trong môi trường Python của dự án:

| Thành phần | Giá trị xác minh thực tế |
| :--- | :--- |
| **Python version** | `3.14.6` (MSC v.1944 64 bit AMD64) |
| **`DEFAULT_MODEL_VERSION`** | `lex-v1+uts` |
| **`is_underthesea_active()`** | `True` |
| **`underthesea` version** | `9.5.0` |
| **`scikit-learn` version** | `1.9.0` |

Lệnh tái lập đánh giá:

```powershell
py -m scripts.eval_reviews_nlp --input data/review_annotation_ann01.csv
```

---

## 3. Dataset Description

Kiểm toán từ bảng `cinema_dw.review_raw` và file đầu vào `data/review_annotation_ann01.csv`:

| Chỉ số | Giá trị thực tế | Ghi chú |
| :--- | :--- | :--- |
| **Tổng số review** | `210` | `210` `review_id` duy nhất |
| **Review có văn bản** | `165` | `has_text = TRUE AND review_text IS NOT NULL AND BTRIM(review_text) <> ''` |
| **Review không có văn bản** | `45` | `has_text = FALSE` (không đưa vào đánh giá text-only) |
| **Phạm vi mẫu đánh giá** | `165 / 165` (100% census) | Đánh giá toàn bộ review có văn bản, không lấy mẫu ngẫu nhiên |
| **Phạm vi rạp** | Chỉ phủ `CN01` (CGV Landmark 81) | CN02 và CN03 chưa có review trong `review_raw` |
| **Đặc điểm văn bản** | Đa ngôn ngữ (Việt, Anh, Nhật, Hàn), gồm cả review ngắn (`min = 2`, `median = 121`, `avg = 206.57`, `max = 1292` ký tự) | Có `13` review `< 15` ký tự và `31` review không dấu / tiếng Anh / ngắn theo heuristic |

**Lưu ý phạm vi:** Không suy rộng kết quả từ tập `165` review của `CN01` sang tất cả các rạp khác (`CN02`, `CN03`) hoặc toàn bộ tập khách hàng.

---

## 4. Annotation Methodology

- **Người gán nhãn:** Một người gán nhãn duy nhất (`ANN_01`) hoàn thành toàn bộ `165 / 165` dòng (`valid_done = 165`, `pending = 0`, `missing = 0`, `invalid = 0`).
- **Nhiệm vụ gán nhãn:**
  - Gán một nhãn cảm xúc (`POSITIVE`, `NEUTRAL`, `NEGATIVE`) cho mỗi review.
  - Gán chủ đề theo dạng đa nhãn (**multi-label**) trên 6 nhóm chủ đề.
- **Quy tắc gán nhãn mù (Blind Annotation):**
  - Nhãn được xác định thuần túy từ nội dung văn bản (`review_text`).
  - File gán nhãn chỉ chứa 6 cột (`review_id`, `review_text`, `human_sentiment`, `human_topics`, `annotator_id`, `annotation_status`); hoàn toàn không chứa `rating`, `sentiment_rating`, `sentiment_text`, `sentiment_final` hay kết quả dự đoán của NLP.
- **Tình trạng đối chiếu:**
  - Chưa có `ANN_02`.
  - Không có Inter-Annotator Agreement.
  - Không tính Cohen's Kappa (chỉ tính được khi có từ 2 người gán nhãn trở lên).
  - Chưa có Gold Standard hai người được xác nhận.
- **Thuật ngữ chuẩn sử dụng:** **Single-Annotator Reference Labels**.

---

## 5. Evaluation Protocol

- **Hàm được đánh giá:** `sentiment_from_text()` và `extract_topics()` trong `reviews/nlp.py` (chế độ **text-only**).
- **Loại trừ rò rỉ nhãn:** Tuyệt đối không dùng `sentiment_final` (vốn kết hợp `rating`) để đánh giá mô hình text-only.
- **Biện pháp bảo vệ trong `scripts/eval_reviews_nlp.py`:**
  - `confirm_gold_standard()` kiểm định hợp lệ trên file tạm trước khi ghi trạng thái `CONFIRMED` ra file đích.
  - `FORBIDDEN_LEAKAGE_COLUMNS` chặn toàn bộ các cột có nguy cơ rò rỉ (`rating`, `sentiment_rating`, `sentiment_text`, `sentiment_final`, `pred_sentiment`, `pred_topics`, `nlp_sentiment`, `nlp_topics`).

---

## 6. Sentiment Classification Results (Preliminary)

Đánh giá trên `165 / 165` review (`117` dự đoán đúng, `48` dự đoán sai):

| Chỉ số tổng hợp | Giá trị |
| :--- | :---: |
| **Accuracy** | `0.7091` (`117 / 165`) |
| **Macro-F1** | `0.6239` |
| **Weighted-F1** | `0.7176` |

### Confusion Matrix

Thứ tự nhãn: `NEGATIVE`, `NEUTRAL`, `POSITIVE`.

| Actual \ Predicted | NEGATIVE | NEUTRAL | POSITIVE | Support |
| :--- | :---: | :---: | :---: | :---: |
| **NEGATIVE** | **39** | 11 | 6 | 56 |
| **NEUTRAL** | 1 | **8** | 15 | 24 |
| **POSITIVE** | 4 | 11 | **70** | 85 |
| **Tổng dự đoán** | 44 | 30 | 91 | **165** |

### Per-Class Sentiment Metrics

| Class | Precision | Recall | F1 | Support | Tỷ lệ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **NEGATIVE** | `0.8864` | `0.6964` | `0.7800` | 56 | 33.94% |
| **NEUTRAL** | `0.2667` | `0.3333` | `0.2963` | 24 | 14.55% |
| **POSITIVE** | `0.7692` | `0.8235` | `0.7955` | 85 | 51.52% |

### Nhận xét sơ bộ về Sentiment

- `POSITIVE` (`F1 = 0.7955`) và `NEGATIVE` (`F1 = 0.7800`) đạt mức tương đối tốt trên tập Single-Annotator Reference Labels; đặc biệt `NEGATIVE` có Precision cao (`0.8864`), cho thấy mô hình ít gắn nhầm review tích cực/trung tính thành tiêu cực.
- `NEUTRAL` có `F1` thấp nhất (`0.2963`, `P = 0.2667`, `R = 0.3333`, `n = 24`): phần lớn review `NEUTRAL` theo nhãn `ANN_01` bị mô hình dự đoán lệch sang `POSITIVE` (`15 / 24`), phản ánh khó khăn của mô hình từ điển khi phân biệt nhận xét trung lập/lẫn lộn ý với khen ngợi nhẹ.
- Tổng cộng có `48` review dự đoán sai; cần thận trọng khi diễn giải và không suy rộng khả năng tổng quát hóa sang dữ liệu ngoài `CN01`.

---

## 7. Topic Classification Results (Multi-Label, Preliminary)

| Chỉ số tổng hợp | Giá trị |
| :--- | :---: |
| **Micro-F1** | `0.6228` |
| **Macro-F1** | `0.5471` |

| Topic | Precision | Recall | F1 | Support | Tỷ lệ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Thái độ phục vụ** | `0.7647` | `0.8000` | `0.7820` | 65 | 39.39% |
| **Phòng chiếu & Âm thanh** | `0.6757` | `0.7246` | `0.6993` | 69 | 41.82% |
| **Khác** | `0.5000` | `0.6829` | `0.5773` | 41 | 24.85% |
| **Giá cả & Vé** | `0.4286` | `0.4737` | `0.4500` | 19 | 11.52% |
| **Vệ sinh** | `0.6000` | `0.3214` | `0.4186` | 28 | 16.97% |
| **Hàng chờ & Bắp nước** | `0.2500` | `0.6154` | `0.3556` | 13 | 7.88% |

### Nhận xét sự khác biệt giữa các chủ đề

- **Nhóm chủ đề đạt hiệu quả cao (`Thái độ phục vụ` F1 = `0.7820`, `Phòng chiếu & Âm thanh` F1 = `0.6993`):** Chiếm tỷ trọng lớn nhất (`n = 65` và `n = 69`) và có hệ thống từ khóa trực diện hơn (nhân viên, phục vụ, ghế, màn hình, âm thanh).
- **Nhóm `Vệ sinh` (`F1 = 0.4186`):** Precision ở mức trung bình (`0.6000`) nhưng Recall thấp (`0.3214`, `n = 28`), cho thấy nhiều phản ánh về vệ sinh/côn trùng/mùi được diễn đạt gián tiếp hoặc bằng tiếng Anh (ví dụ nhắc *"cockroach"*) chưa được phủ đủ trong bộ từ khóa.
- **Nhóm `Hàng chờ & Bắp nước` (`F1 = 0.3556`) và `Giá cả & Vé` (`F1 = 0.4500`):** Có ít mẫu hơn (`n = 13`, `n = 19`); riêng `Hàng chờ & Bắp nước` có Precision rất thấp (`0.2500`) do từ khóa dễ khớp nhầm với các ngữ cảnh khác ngoài rạp hoặc đơn hàng.

---

## 8. Error Analysis

Trong **48 trường hợp dự đoán sai sentiment**, công cụ đánh giá tự động thống kê các dấu hiệu xuất hiện như sau:

| Dấu hiệu tự động phát hiện (Heuristic Flags) | Số lượng trong 48 lỗi |
| :--- | :---: |
| Chứa dấu hiệu phủ định | `17` |
| Không có dấu tiếng Việt theo heuristic (bao gồm tiếng Anh, Nhật, Hàn, không dấu) | `16` |
| Có nhiều chủ đề | `9` |
| Review ngắn (`< 15` ký tự) | `4` |

> **Lưu ý phương pháp:** Các nhóm dấu hiệu trên **có thể trùng nhau** trên cùng một review; tuyệt đối không cộng các con số này thành 48 và không xem đây là các nguyên nhân độc lập. Cần phân biệt giữa **dấu hiệu tự động phát hiện** và **nguyên nhân sai được quan sát từ nội dung mẫu lỗi**.

Các dạng lỗi thực tế quan sát được từ các mẫu sai tiêu biểu (giữ nguyên nhãn `ANN_01`, không chỉnh sửa để làm đẹp kết quả):

1. **Phủ định tiếng Việt & cấu trúc tương phản:** Review có mệnh đề khen ở đầu nhưng phàn nàn ở sau (ví dụ: `"Chất lượng rạp tốt. Mình đặt hai vé xem film, gọi thêm 1 bắp, 2 nước nhưng không hiểu sao được cả một Combo chà bá..."` → thực tế `NEGATIVE`, mô hình đoán `POSITIVE`), hoặc cấu trúc tiếng Anh tương phản (`"Nice but not great"` → thực tế `NEUTRAL`, mô hình đoán `POSITIVE`).
2. **Từ lóng, viết tắt, teencode:** Cách viết tắt hoặc tiếng lóng chưa có trong từ điển phủ định/tiêu cực (ví dụ: `"Bọn lol gài khách"` → `NEGATIVE` đoán `NEUTRAL`; `"Nhân viên nói ch rất láo chèo kéo làm khách tốn tiền..."` → `NEGATIVE` đoán `POSITIVE`).
3. **Review ngắn / thiếu ngữ cảnh / ngoài miền rạp:** Ví dụ `"Vợt xịn"` (`NEUTRAL` đoán `POSITIVE`) — từ khen ngắn nhưng không phản ánh trải nghiệm xem phim tại rạp.
4. **Review đa ý & đa chủ đề:** Review vừa nhắc chất lượng phòng chiếu vừa phàn nàn dịch vụ/bắp nước khiến điểm từ điển bị triệt tiêu hoặc nghiêng sai hướng (`9` lỗi có nhiều chủ đề).
5. **Review đa ngôn ngữ:** Dữ liệu thực tế chứa tiếng Anh (`"10 min into the movie, there’s a cockroach on my armrest..."` → `NEGATIVE` đoán `NEUTRAL`), tiếng Nhật (`"スケート場、スーパー、飲食店も有って便利です！"` → `NEUTRAL` đoán `POSITIVE`), tiếng Hàn (`"2층 식당에서 밥먹음..."` → `NEUTRAL` đoán `POSITIVE`). Mô hình từ điển hiện tại không xử lý được ngữ nghĩa tiếng Nhật/Hàn và bỏ sót một số biểu đạt tiêu cực tiếng Anh.
6. **Tính mơ hồ giữa `NEUTRAL` và `POSITIVE`/`NEGATIVE`:** Đặc biệt ở các review mô tả sự việc trung tính hoặc khen nhẹ kèm lưu ý, dẫn đến ranh giới `NEUTRAL` có `F1 = 0.2963` và dễ bị ảnh hưởng bởi quan điểm chủ quan của một người gán nhãn.

---

## 9. Scientific Limitations

Báo cáo công bố rõ các giới hạn khoa học tối thiểu sau:

1. **Chỉ có một người gán nhãn (`ANN_01`):** Kết quả có thể chịu thiên lệch chủ quan cá nhân của một annotator.
2. **Không có Cohen's Kappa:** Không đo được mức độ đồng thuận liên người gán nhãn (inter-annotator agreement).
3. **Chưa có Gold Standard được xác nhận độc lập:** Chưa có `ANN_02` và bước phân xử (`ADJ_01`) để xác lập Gold Standard hai người.
4. **Cỡ mẫu nhỏ (`165` review có văn bản):** Các lớp/chủ đề ít mẫu như `NEUTRAL` (`n = 24`) hay `Hàng chờ & Bắp nước` (`n = 13`) có phương sai ước lượng lớn.
5. **Chỉ có dữ liệu review của `CN01` (CGV Landmark 81):** Chưa có dữ liệu từ `CN02` và `CN03`.
6. **Tính không đồng nhất cao về ngôn ngữ và độ dài:** Bao gồm tiếng Việt có dấu, không dấu, teencode, tiếng Anh, tiếng Nhật, tiếng Hàn và các review rất ngắn (`< 15` ký tự).
7. **Không chứng minh được hiệu quả mô hình trên các rạp khác:** Không thể ngoại suy độ chính xác hiện tại sang các chi nhánh rạp khác.
8. **Không chứng minh được tác động vận hành ngoài thực tế:** Kết quả đánh giá offline trên nhãn `ANN_01` không đồng nghĩa với hiệu quả can thiệp vận hành khi triển khai thực tế.

---

## 10. Regression Tests & Technical Verification

Kết quả chạy kiểm thử tự động sau khi hoàn tất các bản vá Task 8 (`scripts/eval_reviews_nlp.py` và `tests/test_eval_reviews_nlp.py`):

- `py -m pytest tests/test_eval_reviews_nlp.py tests/test_reviews_nlp.py -v`: **57 passed, 0 failed, 0 skipped, 18 warnings** (warnings từ `sklearn` trên các test case synthetic một nhãn để kiểm tra hành vi biên `cohen_kappa_score`).
- `py -m pytest -q`: **377 passed, 0 failed, 0 skipped, 18 warnings** (toàn bộ test suite của dự án).
- Các test trong `tests/test_eval_reviews_nlp.py` và `tests/test_reviews_nlp.py` sử dụng **dữ liệu synthetic** và không kết nối database để kiểm chứng tính đúng đắn logic của pipeline đánh giá và NLP; **không phải** là độ chính xác thực nghiệm của mô hình NLP trên dữ liệu thật.

---

## 11. Conclusion

- **Trạng thái Task 8:** `TASK 8 — PRELIMINARY EVALUATION COMPLETED`
- **Tính chất kết quả:** `is_official_result = False` (đánh giá sơ bộ trên **Single-Annotator Reference Labels**).
- **Trạng thái Gold Standard:** `OFFICIAL_NLP_GOLD_STANDARD_STATUS — PENDING_DUAL_ANNOTATION`.
- Khi có `ANN_02` hoàn chỉnh, quy trình sẽ tiếp tục tính Cohen's Kappa, xuất danh sách bất đồng, phân xử (`ADJ_01`), xác nhận Gold Standard và đánh giá lại để đạt trạng thái chính thức.
