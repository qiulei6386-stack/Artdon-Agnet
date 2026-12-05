# Soulighting AI Workflow Center — bản mẫu giao diện (giai đoạn 1)

Bản mẫu web cho máy tính, giao diện quản trị tiếng Trung, chạy hoàn toàn bằng dữ liệu minh họa.
Không có đăng nhập, cơ sở dữ liệu, API key hay backend. Không gửi email hoặc WhatsApp thật, không tạo báo giá, đơn hàng hay sửa ERP thật.

## Cập nhật 2026-12-06: bố cục bàn làm việc mới

Giao diện hiện đã nối với backend thật (thư mục `backend/`), nên phần mô tả "bản mẫu chỉ có dữ liệu minh họa" bên dưới chỉ còn đúng cho kịch bản ② và ③. Bố cục và cách thao tác được thiết kế lại như sau:

- **Ba cột.** Bên trái là danh sách khách hàng (lọc theo tên / quốc gia, tab `待我处理`), ở giữa là sơ đồ quy trình, bên phải là khu làm việc của nút đang chọn. Khu làm việc nằm cố định bên phải nên không che sơ đồ; nút `⇤ / ⇥` đổi độ rộng.
- **Mỗi nút một khu làm việc riêng.** `客户搜寻` chỉ có việc tìm khách (tìm ngay, kế hoạch tìm hằng ngày, nhập CSV); `深度背调` chỉ có báo cáo điều tra của khách đang chọn; `审阅入库` chỉ có căn cứ và nút quyết định; `营销触达` chỉ có thư, lịch gửi và nút phê duyệt. Không còn cửa sổ dùng chung. `系统后台` (góc phải trên) chỉ còn phần quản trị: đăng nhập, báo giá / đơn hàng, tài liệu, mô hình phía máy chủ.
- **Bấm khách hàng là tới đúng bước đang chờ.** Hàng chip số bước ở đầu khu làm việc để chuyển nhanh giữa các bước.
- **Sơ đồ đi từ trái sang phải ở cả hai hàng**, có đánh số bước; đường nối giữa hai hàng đi vòng theo lối giữa, không cắt qua nút. Khi khu làm việc mở và sơ đồ quá nhỏ, sơ đồ tự lấy nút đang chọn làm tâm.
- **Robot và đường nối đi theo việc thật.** Khi backend đang tìm khách, điều tra, hoặc AI đang viết thư, nút đó chuyển sang `处理中`: robot làm việc, thanh tiến độ chạy, đường nối vào nút có điểm sáng chạy. Khi xong, robot nhảy mừng, một vệt sáng chạy sang nút kế tiếp và robot ở đó nhảy lên nhận việc. Đường nối dẫn tới bước đang chờ người xử lý có một điểm sáng màu hổ phách chạy chậm.
- Thông báo ngắn hiện ở cạnh dưới sơ đồ; mỗi thao tác đang chạy hiện ngay trong thẻ hành động của nút đó.

Tệp thêm trong lần này: `css/shell.css` (ba cột), `css/panels.css` (nội dung khu làm việc), `js/panel.js` (danh sách khách và khu làm việc), `js/api-panels.js` (bốn khu làm việc nối backend), `js/api-actions.js` (thao tác của bốn nút đó), `js/i18n-dict-7.js` (từ điển cho giao diện mới). `js/api-discovery.js` và `js/api-research.js` đã được thay bằng hai tệp `api-panels` / `api-actions`.

Xem thử trên máy mà không đụng tới máy chủ thật:

```bash
python3 dev/mock_api.py 8769
```

Mở `http://127.0.0.1:8769/`, đăng nhập bằng tài khoản và mật khẩu bất kỳ. Dữ liệu là giả, khởi động lại là về như cũ.

Đã kiểm tra bằng backend giả này: đăng nhập; chọn khách; điều tra (chờ → đang chạy → xong, báo cáo tự hiện); nhập kho rồi AI viết thư; sửa nội dung, phê duyệt và xếp lịch; khu tìm khách; kịch bản ② và ③; giao diện Sáng; tiếng Anh. Chưa kiểm tra với backend thật trên raxlio.com, và chưa quan sát chuyển động bằng mắt vì trình duyệt kiểm tra bật chế độ giảm chuyển động.

## Tệp

| Tệp | Nội dung |
| --- | --- |
| `index.html` | Khung HTML; nạp `css/styles.css` và các tệp `js/` theo thứ tự. Giữ đoạn script nhỏ trong `<head>` đọc `localStorage` để đặt giao diện và ngôn ngữ trước khi trang hiện, tránh nháy màn hình. |
| `css/styles.css` | Toàn bộ kiểu dáng, gồm biến màu của giao diện Tối và Sáng. |
| `js/data.js` | Hàm tiện ích, thư viện sản phẩm, quy tắc cấu hình, bảng giá mẫu, lịch theo múi giờ, khách hàng mẫu. |
| `js/engine.js` | Nguồn trạng thái duy nhất `S` và đồng hồ mô phỏng. |
| `js/nodes.js` | Định nghĩa nút và đường nối của ba kịch bản. |
| `js/llm.js` | Kết nối mô hình, phân công tác vụ, lưu khóa API, nhật ký lệnh gọi. |
| `js/modals.js` | Các đoạn HTML và toàn bộ nội dung cửa sổ (`WORK`). |
| `js/actions.js` | Toàn bộ thao tác người dùng (`A`) và chuyển trạng thái nghiệp vụ. |
| `js/canvas.js` | Vẽ canvas và hình minh họa SVG (`ART`). |
| `css/robots.css` | Màu và chuyển động của robot theo trạng thái nút. |
| `css/fx.css` | Hiệu ứng luân chuyển trên đường nối, hiệu ứng chuyển trạng thái của nút và phản hồi thao tác. |
| `js/fx.js` | Logic của các hiệu ứng trên: điểm sáng chạy trên đường nối, vệt sáng bàn giao, hiệu ứng một lần khi nút đổi trạng thái. |
| `js/robots.js` | Hình robot SVG của từng nút: kiểu đầu theo quy trình, ăng-ten, dụng cụ, màu. |
| `js/i18n-dict-1.js` … `js/i18n-dict-5.js` | Từ điển Trung–Anh chia làm 5 phần, mỗi phần khoảng 300 dòng, đăng ký vào `window.DICT_PARTS`. |
| `js/i18n-dict-6.js` | Phần từ điển bổ sung cho robot. |
| `js/i18n.js` | Ghép từ điển, bộ dịch, MutationObserver, chuyển ngôn ngữ và giao diện Sáng/Tối. |
| `js/app.js` | Sự kiện DOM, kéo / phóng to canvas, khởi động vòng lặp chính và `window.__sl`. |

Không dùng công cụ build và không dùng `type="module"`, nên vẫn mở được bằng nhấp đúp. Các tệp script thường được nạp với `defer` theo đúng thứ tự trên; mỗi tệp không quá 350 dòng.
| `index-v1-backup.html` | Bản mẫu cũ trước lần viết lại này, giữ để đối chiếu. |
| `index-v2-backup.html` | Bản trước khi thêm phần cài đặt mô hình. |
| `index-v3-backup.html` | Bản trước khi thêm song ngữ và giao diện Sáng. |
| `README.md` | Tài liệu này. |

## Cách mở

- Nhấp đúp `index.html` để mở bằng trình duyệt.
- Hoặc chạy máy chủ tĩnh rồi mở `http://127.0.0.1:8768`:

```bash
python3 -m http.server 8768 --bind 127.0.0.1
```

## Trải nghiệm ba kịch bản

Nút `?` trên thanh công cụ bên trái mở cùng hướng dẫn này ngay trong trang.

### 1. Từ tìm kiếm khách hàng đến đơn hàng (`① 获客到订单`)

Ô `当前客户` ở góc trên bên trái chọn khách hàng. Bốn khách hàng mẫu dừng ở bốn giai đoạn khác nhau. Nút `客户搜寻` là nhiệm vụ tổng hợp; các nút còn lại là luồng riêng của khách hàng đang chọn. Chấm nhỏ ở góc dưới thẻ nút cho biết còn khách hàng khác đang ở nút đó.

| Khách hàng | Trạng thái lúc mở | Việc nên thử |
| --- | --- | --- |
| Aurora Lighting | Bản nháp câu hỏi bổ sung đang chờ duyệt | `回复与需求解析` → `审阅回复草稿` → `批准并模拟发送` → `模拟客户补充信息`. Sau đó luồng tự chạy đến `报价审批`. |
| Viet Lumen Co. | Hồ sơ chờ người phụ trách xác nhận | `负责人确认入库` → sửa hồ sơ → `确认入库`. Thư giới thiệu được soạn tự động rồi chờ duyệt. |
| Nordlys Retail AS | Đã gửi thư, chờ phản hồi | Trong `营销触达`: `模拟客户回复` hoặc `模拟客户拒收`, xem các lần liên hệ chưa gửi bị hủy. |
| Saigon Decor JSC | Đang kiểm tra cấu hình và tra giá thành song song | Tra giá thành phát hiện phụ kiện `ACC-HC-02` thiếu giá, luồng dừng chờ bổ sung. |

### 2. Báo giá bằng một câu lệnh (`② 一句话报价`)

Gửi câu lệnh ở ô nhập phía dưới → kiểm tra thẻ kết quả phân tích, sửa khách hàng, số lượng, tiền tệ, cấu hình → `确认并开始` → kiểm tra cấu hình và tra giá thành chạy song song → bản nháp báo giá → `提交审批` → `通过` hoặc `退回修改` → `模拟客户确认` → đơn hàng mô phỏng.

Câu lệnh mẫu cho ra 19,13 USD/bộ, tổng 9.565,00 USD. Đổi số lượng thành 1000 thì đơn giá còn 18,54 USD. Đổi lại đúng tham số cũ thì giá quay về đúng 19,13 USD.

### 3. Tạo tài liệu kỹ thuật (`③ 技术资料`)

Nhánh kết xuất và nhánh CAD chạy song song; Data Sheet chỉ được tổng hợp khi cả hai xong. Nhấp `3D 渲染` để đổi máy kết xuất. Ở `资料审批` có thể thông qua, hoặc trả lại để làm lại Data Sheet, nhánh kết xuất hay nhánh CAD.

### Thanh trên cùng

- `暂停` / `继续`: dừng cả tiến trình nhiệm vụ lẫn chuyển động trên đường nối.
- `模拟接口故障`: làm hỏng một lệnh gọi API hoặc mô hình đang chạy trong luồng hiện tại; thử lại ngay trên nút.
- `模拟重复事件`: gửi lại sự kiện bên ngoài gần nhất; hệ thống ghi nhận là trùng và không làm gì thêm.
- `待我处理`: danh sách mọi việc cần xác nhận, phê duyệt, bổ sung hoặc thử lại, trên cả ba kịch bản.

## Khả năng đã thực hiện

- Canvas kéo thả nút, đường nối đi theo; di chuyển, phóng to, thu nhỏ, căn vừa màn hình, khôi phục bố cục.
- Bảng chi tiết nổi cạnh nút: nhiệm vụ, đầu vào, nội dung xử lý, đầu ra, lý do chờ, thao tác, sự kiện gần nhất.
- Một nguồn trạng thái duy nhất cho trạng thái nút, tiến độ, hiệu ứng đường nối và nhật ký.
- Sáu trạng thái bằng chữ và màu: `待执行`, `处理中`, `等待回复`, `待审批`, `已完成`, `失败`.
- Mỗi thẻ nút ghi loại tác vụ: `AI`, `规则`, `计算`, `API`, `人工`, `汇总`.
- Mỗi khách hàng có luồng riêng, tách khỏi nhiệm vụ tổng hợp.
- Hồ sơ khách hàng phân biệt `已查到` / `推测` / `未知`; chống trùng theo tên miền, email, số điện thoại.
- Lịch tiếp thị tính theo múi giờ và giờ làm việc của khách hàng; phản hồi, từ chối hoặc tiếp quản sẽ hủy hay treo các lần liên hệ chưa gửi.
- Hội thoại nhiều kênh (email, WhatsApp, website) gắn vào cùng một hồ sơ; trích xuất nhu cầu, thiếu thông tin thì tạo câu hỏi bổ sung.
- Kiểm tra cấu hình theo quy tắc và tra giá thành theo mã vật tư chạy song song; thiếu giá thành thì dừng chờ bổ sung, không tính bằng 0.
- Bản nháp báo giá có phiên bản; gửi duyệt, thông qua, trả lại, gửi lại; xem trước phiếu báo giá.
- Phê duyệt xong chuyển sang chờ khách hàng xác nhận; chỉ sau khi xác nhận mới tạo đơn hàng mô phỏng, giữ liên kết khách hàng → báo giá → đơn hàng.
- Sổ khóa chống trùng cho mọi thao tác gửi, ghi, tạo đơn: thử lại sau lỗi không lặp lại thao tác đã xong.
- Tiếp quản thủ công tạm dừng các tác vụ tự động của luồng đó.
- Chế độ `流程编辑`: kéo nút, sửa tên, thời lượng và tham số mẫu.

Chức năng dự kiến, đã ghi nhãn `规划中` trên giao diện: thêm nút, sửa đường nối, thêm nguồn khách hàng, kết nối hệ thống thật.

## Robot trên từng nút

Mỗi nút nhiệm vụ có một robot nhỏ ở góc trái thẻ, thay cho ô chữ trước đây. Robot cũng hiện trong bảng chi tiết của nút, kèm dòng mô tả nó đang làm gì.

Phân loại theo quy trình:

| Quy trình | Kiểu đầu robot |
| --- | --- |
| `① 获客到订单` | Đầu tròn |
| `② 一句话报价` | Đầu vuông |
| `③ 技术资料` | Đầu lục giác |

Trong cùng một quy trình, mỗi nút có ăng-ten, màu và dụng cụ cầm tay riêng theo công việc: kính lúp (tìm khách hàng), biểu đồ (phân tích), phong bì (thư giới thiệu), bong bóng chat (trả lời), bánh răng (ghép sản phẩm), đồng xu (giá thành), con dấu (phê duyệt), đồng hồ (chờ khách xác nhận), hộp (đơn hàng), máy ảnh (kết xuất), thước (ghi kích thước), sách (thư viện tài liệu)...

Trạng thái của robot đi theo trạng thái của nút:

| Trạng thái nút | Robot |
| --- | --- |
| `待执行` | Đứng yên, nhắm mắt, mờ đi, có chữ z |
| `处理中` | Nhún người, tay cầm dụng cụ làm việc, mắt đảo, ăng-ten và đèn ngực nhấp nháy |
| `等待回复` | Thân đứng yên, mắt nhìn trái phải chậm, ăng-ten đung đưa |
| `待审批` | Giơ tay vẫy, dấu chấm than màu vàng nhấp nháy trên đầu |
| `已完成` | Đứng yên, mắt cười, dấu tích xanh |
| `失败` | Mắt chữ X, nghiêng người, rung ba lần rồi đứng yên, dấu chấm than đỏ |

Khi bấm `暂停`, mọi robot dừng tại chỗ. Khi một luồng được tiếp quản thủ công, robot của luồng đó dừng, các robot khác vẫn chạy. Nếu hệ điều hành bật "giảm chuyển động", robot không chuyển động nhưng vẫn đổi mắt và dấu hiệu theo trạng thái.

Bảng minh họa sáu trạng thái nằm trong hướng dẫn (nút `?`).

## Hiệu ứng luân chuyển và phản hồi

Trên đường nối:

- **Điểm sáng chạy:** đường nối đang hoạt động có ba điểm sáng chạy đều từ nút trước sang nút sau.
- **Vệt sáng bàn giao:** khi một nút vừa bắt đầu, một vệt sáng có đầu sao chổi lao từ nút trước sang nút đó, trên mọi đường nối đi vào. Ở điểm hợp nhất (ví dụ kiểm tra cấu hình và tra giá thành cùng xong) hai vệt chạy vào cùng lúc.
- **Đổi màu mượt:** đường nối chuyển màu dần khi đổi trạng thái.

Trên nút, mỗi lần đổi trạng thái có một hiệu ứng một lần:

| Chuyển sang | Hiệu ứng |
| --- | --- |
| `处理中` | Thẻ bật sáng, vòng sáng xanh lam lan ra |
| `等待回复` | Vòng sáng tím lan ra |
| `待审批` | Thẻ nảy lên hai lần kèm hai vòng sáng vàng |
| `已完成` | Thẻ phồng nhẹ, vòng sáng xanh lá; nếu vừa được duyệt thủ công thì bắn thêm tia sáng |
| `失败` | Thẻ rung ngang, vòng sáng đỏ và tia sáng đỏ |
| Nút cuối của quy trình hoàn thành | Chùm tia sáng lớn |

Ngoài ra nút đang xử lý và nút chờ duyệt có quầng sáng "thở" theo đồng hồ mô phỏng, thanh tiến độ có vệt sáng lướt, nhãn trạng thái nảy khi đổi chữ.

Phản hồi thao tác: nút bấm có vòng sáng khi nhấn; bảng chi tiết, cửa sổ, danh sách việc cần làm và thông báo trượt vào thay vì hiện đột ngột; số trên `待我处理` nảy khi thay đổi; đổi kịch bản thì các nút lần lượt đi vào, đổi khách hàng thì cả sơ đồ chuyển mờ nhanh; ô kết quả ở phần báo giá nháy viền khi trạng thái đổi.

Các hiệu ứng liên tục chạy theo đồng hồ mô phỏng, nên bấm `暂停` thì dừng cùng lúc. Khi hệ điều hành bật "giảm chuyển động", toàn bộ hiệu ứng ở mục này tắt và giao diện trở về kiểu đường nối nét đứt như trước.

## Ngôn ngữ giao diện và giao diện Sáng / Tối

Hai nút ở bên phải thanh trên cùng, cạnh `运行查看 / 流程编辑`:

- **`EN` / `中文`:** chuyển giao diện giữa tiếng Trung và tiếng Anh.
- **`☀ 浅色` / `☾ 深色`:** chuyển giữa giao diện Sáng (trắng) và Tối (đen).

Lựa chọn được lưu trong trình duyệt, lần sau mở lại vẫn giữ nguyên. Mặc định là tiếng Trung, giao diện Tối.

Cách tiếng Anh hoạt động: giao diện vẫn được viết bằng tiếng Trung; khi bật tiếng Anh, một từ điển Trung–Anh (khoảng 1.500 mục) dịch phần hiển thị, gồm chữ, chú thích khi rê chuột và chữ gợi ý trong ô nhập. Chuyển lại tiếng Trung thì trả về nguyên văn. Dữ liệu nghiệp vụ và logic không đổi, nên giá trị trong ô chọn, giá, trạng thái giữ nguyên khi đổi ngôn ngữ.

Giới hạn:

- **Văn phong:** bản tiếng Anh dịch theo cụm từ, đọc hiểu được nhưng có chỗ chưa tự nhiên như người viết, nhất là câu dài ghép từ nhiều phần.
- **Không dịch:** nội dung khách hàng tự gõ hoặc tự sửa, thư và câu trả lời gửi khách hàng (vốn đã là tiếng Anh hoặc tiếng của khách), và kết quả do mô hình thật trả về.
- **Lời nhắc gửi mô hình:** vẫn bằng tiếng Trung; riêng phần phân tích hồ sơ khách hàng sẽ yêu cầu mô hình trả lời bằng tiếng Anh khi giao diện đang ở tiếng Anh.

## Cài đặt mô hình và giao diện API (`模型与接口设置`)

Mở bằng biểu tượng bánh răng trên thanh công cụ bên trái. Đây là phần cài đặt thật, không phải mô phỏng.

| Thẻ | Nội dung |
| --- | --- |
| `模型接入` | Bốn nhà cung cấp: OpenAI (GPT), Google Gemini, Anthropic Claude và giao diện tương thích OpenAI (DeepSeek, 通义千问, cổng nội bộ). Mỗi nhà cung cấp có API Key, Base URL, mô hình mặc định và nút `测试并拉取模型`. |
| `任务分配` | Chọn từng bước AI dùng `演示输出` hay `真实调用`, của nhà cung cấp nào, mô hình nào. |
| `业务系统接口` | Ghi địa chỉ API của CRM, 易飞 ERP, 黑湖小工单, báo giá, sản phẩm, email, WhatsApp, website, n8n. Chỉ lưu, chưa gọi (chức năng dự kiến). |
| `调用记录` | Các lệnh gọi thật trong phiên: nhà cung cấp, mô hình, thời gian, số token, kết quả. |

Gợi ý phân công ghi trong trang:

| Bước | Gợi ý | Lý do |
| --- | --- | --- |
| Bổ sung và phân tích hồ sơ khách hàng | Gemini | Hợp với đọc trang dài và tìm kiếm có dẫn nguồn. Lệnh gọi thật trong bản mẫu không tìm kiếm trên mạng, chỉ phân tích dữ liệu đã có. |
| Soạn thư giới thiệu | GPT | Viết thư thương mại đa ngôn ngữ. |
| Trích xuất nhu cầu và soạn trả lời | Gemini | Đọc tin nhắn, trả về theo các trường cố định, thiếu thì tạo câu hỏi. |
| Phân tích câu lệnh báo giá | GPT (mô hình nhỏ) | Văn bản ngắn, đầu ra có cấu trúc; lỗi thì tự quay về bộ quy tắc ở frontend. |
| Ghép sản phẩm, kiểm tra cấu hình, giá thành, báo giá | Không dùng mô hình | Luôn lấy từ quy tắc và hệ thống nghiệp vụ; không thể chuyển sang mô hình. |

Đây là gợi ý chung, không phải kết quả đo. Mỗi bước đều đổi được sang nhà cung cấp khác.

Cách hoạt động khi bật `真实调用`:

- Bước đó gọi thẳng API của nhà cung cấp từ trình duyệt và có tính phí theo tài khoản của bạn. Nội dung gửi đi là dữ liệu khách hàng minh họa.
- Nút dừng ở 90% cho đến khi mô hình trả lời. Kết quả vẫn phải qua phê duyệt thủ công; không có gì được gửi thật.
- Gọi lỗi thì nút chuyển sang `失败` kèm thông báo của nhà cung cấp, có `重试` và `改用演示输出`.
- Kết quả trích xuất của mô hình hiển thị để đối chiếu; luồng vẫn chạy theo bảng nhu cầu và bộ quy tắc.

Về khóa API:

- Khóa chỉ nằm trong trình duyệt của bạn. Mặc định lưu trong phiên (đóng trang là mất); đánh dấu `在本浏览器记住密钥` thì lưu trong `localStorage`. Trang không gửi khóa lên máy chủ `raxlio.com`.
- Khi vận hành thật, nên để máy chủ (thông tin xác thực của n8n) gọi API thay cho trình duyệt.
- Có đăng ký sản phẩm trò chuyện (ChatGPT, Gemini, Claude) không có nghĩa là đã có quyền API hay hạn mức API; khóa API được cấp và tính phí riêng.

Về tên mô hình: tên mặc định trong trang (`gpt-6.2-sol`, `gemini-3.8-flash`, `claude-sonnet-5-5`...) chỉ là giá trị gợi ý. Các trang chính thức của OpenAI và Google mà tôi tra ngày 2026-12-05 liệt kê dòng mô hình không thống nhất với nhau, nên hãy bấm `测试并拉取模型` để lấy danh sách hiện hành theo chính khóa của bạn rồi chọn.

Nguồn:
- [OpenAI — Models](https://developers.openai.com/api/docs/models)
- [OpenAI — Pricing](https://developers.openai.com/api/docs/pricing.md)
- [Gemini API — Latest models](https://ai.google.dev/gemini-api/docs/latest-model)
- [Gemini API — Grounding with Google Search](https://ai.google.dev/gemini-api/docs/google-search)

## Nhập khách hàng thủ công

Trong nút `客户搜寻` có `手动录入线索`. Trước khi lưu, hệ thống so tên miền, email, số điện thoại và tên công ty với khách hàng đã có: trùng thì gắn vào khách hàng đó, không tạo mới. Khách hàng mới bắt đầu từ bước bổ sung hồ sơ và vẫn phải được xác nhận mới vào CRM. Bấm `重置` sẽ xóa các khách hàng nhập tay.

## Kết quả tự kiểm tra

Chạy trong trình duyệt ở khung 1440×860, không có lỗi console.

- Kéo nút, cuộn để phóng to, kéo nền để di chuyển, nhấp nút để mở chi tiết: đạt (thao tác chuột thật).
- 80 phép kiểm logic qua ba kịch bản. 78 đạt ngay lần đầu. Hai phép còn lại không đạt vì kịch bản kiểm tra đo sai thời điểm; chạy lại đúng thời điểm thì cả hai đều đạt:
  - "bản nháp chờ tra giá thành": lần đầu đo khi cả hai nhánh đã xong; lần chạy lại xác nhận kiểm tra cấu hình xong, tra giá thành còn dừng thì chưa có bản nháp.
  - "từ chối nhận liên hệ": lần đầu chạy khi cả ba lần liên hệ đã gửi hết; lần chạy lại xác nhận hai lần liên hệ chưa gửi bị hủy và không có gì được gửi thêm.
- Các điểm trong danh sách nghiệm thu đều có phép kiểm đạt: xác nhận trước khi vào CRM, duyệt trước khi gửi, hai nhánh xong mới có bản nháp, trả lại và gửi lại, xác nhận của khách hàng trước khi tạo đơn, giá đổi theo tham số, hủy liên hệ khi có phản hồi, lỗi API và thử lại không tạo đơn trùng, sự kiện trùng bị bỏ qua, tài liệu chỉ vào thư viện sau khi duyệt, trạng thái giữ nguyên khi đổi kịch bản.

Hiệu ứng luân chuyển (bổ sung sau):

- Điểm sáng chỉ hiện trên đường nối đang hoạt động; đứng yên khi tạm dừng, chạy khi tiếp tục.
- Vệt sáng bàn giao xuất hiện trên cả hai đường nối đi vào nút báo giá khi hai nhánh cùng xong, rồi tự tắt.
- Hiệu ứng chờ duyệt, hoàn thành, lỗi và chùm tia khi quy trình kết thúc đều kích hoạt đúng lúc; đổi khách hàng không làm các nút nháy hàng loạt.
- Các lớp hiệu ứng một lần được gỡ sau khi chạy xong. Giá báo giá mẫu vẫn là 19,13 USD.
- Đã chụp một khung hình giữa lúc bàn giao để xem vệt sáng, vòng sáng và tia sáng.
- Trình duyệt kiểm tra bật chế độ giảm chuyển động, nên tôi tạm tắt quy tắc đó để kiểm tra; ở chế độ mặc định của trình duyệt đó, hiệu ứng tắt đúng như thiết kế. Tôi chưa xem hiệu ứng chạy liên tục theo thời gian thực.

Robot (bổ sung sau):

- Đủ 12 robot ở kịch bản ①, kiểu đầu đúng theo từng quy trình; nút tài nguyên không có robot.
- Chuyển động đúng theo trạng thái: đang xử lý, chờ trả lời, chờ duyệt, lỗi; nút chờ thực hiện và nút đã xong đứng yên.
- `暂停` làm mọi robot dừng, `继续` chạy lại; tiếp quản thủ công chỉ dừng robot của luồng đó.
- Giao diện tiếng Anh không sót chữ Trung; đã chụp màn hình ở giao diện Tối và Sáng.
- Trình duyệt kiểm tra đang bật chế độ giảm chuyển động, nên phần chuyển động được kiểm tra bằng cách tạm bỏ quy tắc đó và đọc thuộc tính animation; tôi chưa quan sát trực tiếp robot chuyển động trên màn hình.

Song ngữ và giao diện Sáng (bổ sung sau):

- Quét toàn bộ giao diện tiếng Anh qua cả ba kịch bản, mọi bảng chi tiết nút, mọi cửa sổ và các thẻ cài đặt: không còn chữ Trung nào ngoài các phần cố ý không dịch.
- Giá trị ô chọn giữ nguyên khi giao diện là tiếng Anh (ví dụ chọn `Recessed downlight` vẫn lưu đúng sản phẩm, báo giá tính lại đúng).
- Hồ sơ khách hàng sửa ở giao diện tiếng Anh: trường không sửa không bị đánh dấu là "người phụ trách đã sửa".
- Chuyển tiếng Anh → tiếng Trung → tiếng Anh, Tối → Sáng → Tối: đúng, lựa chọn được lưu sau khi tải lại trang.
- Đã chụp màn hình giao diện Tối và Sáng ở cả hai ngôn ngữ.
- Chưa kiểm tra: một người đọc tiếng Anh bản ngữ đánh giá văn phong; độ tương phản màu theo chuẩn WCAG.

Phần cài đặt mô hình (bổ sung sau):

- 25 phép kiểm với máy chủ API giả lập: 24 đạt. Phép không đạt là do tôi đặt ngưỡng sai (chờ ít nhất 8 lệnh gọi trong nhật ký, thực tế kịch bản chỉ tạo 7); nhật ký ghi đủ 7 lệnh gọi.
- Gọi thử ba địa chỉ thật bằng khóa giả từ trình duyệt: OpenAI trả 401, Gemini trả 400, Claude trả 401, đều kèm thông báo khóa không hợp lệ. Vậy trình duyệt kết nối được tới cả ba và lỗi hiển thị đúng.
- Chưa kiểm tra một lệnh gọi thành công với khóa thật, vì tôi không có và không nhập khóa của bạn. Đường xử lý kết quả thành công mới chỉ được kiểm tra với phản hồi giả lập.
- Chưa kiểm tra giao diện tương thích OpenAI với một nhà cung cấp cụ thể.

Chưa kiểm tra: màn hình hẹp hơn 1180px (chỉ có điều chỉnh bố cục cơ bản), và trình duyệt khác ngoài trình duyệt xem trước.

## API thật cần kết nối ở giai đoạn sau

| Nút trong bản mẫu | Hệ thống quản lý dữ liệu | Cần kết nối |
| --- | --- | --- |
| `客户搜寻` | Nền tảng tìm khách hàng (chưa chọn), website | API tìm kiếm, API nhận yêu cầu liên hệ từ website, nhập danh sách |
| `资料补全与分析` | API mô hình AI | Nhà cung cấp mô hình, thông tin xác thực, ngân sách |
| `负责人确认入库` | CRM tự xây dựng | API khách hàng tiềm năng, tra trùng theo tên miền / email / số điện thoại |
| `营销触达` | Dịch vụ email | Gửi, nhận, lên lịch, hủy đăng ký |
| `回复与需求解析` | Email, WhatsApp, website | Webhook tin nhắn đến, API gửi trả lời |
| `产品匹配`, `配置校验` | Hệ thống quản lý sản phẩm | Thư viện sản phẩm, quy tắc cấu hình |
| `成本查询` | 易飞 ERP | Giá thành vật tư, tồn kho, thời gian giao hàng |
| `报价草稿`, `报价审批` | Hệ thống báo giá | Tạo báo giá, phiên bản, trạng thái phê duyệt |
| `ERP 订单` | 易飞 ERP, 黑湖小工单 | Tạo đơn bán hàng, đồng bộ sang sản xuất |
| `3D 渲染`, nhánh CAD | Máy kết xuất tại văn phòng | Hàng đợi kết xuất, chuyển đổi STEP, đo hình học |
| `产品资料库` | Thư viện sản phẩm, website | API tài liệu sản phẩm, khu vực tải tài liệu |

Giá thành, giá bán, chiết khấu, tồn kho và thời gian giao hàng phải lấy từ các hệ thống trên hoặc từ quy tắc đã xác định, không để mô hình ngôn ngữ tạo ra.

## WhatsApp: cần xác minh trước khi kết nối thật

Bản mẫu chưa kết nối WhatsApp. Mọi tin nhắn và bản nháp trả lời WhatsApp trong giao diện là mô phỏng, luôn ở trạng thái chờ duyệt. Nội dung dưới đây tóm tắt từ tài liệu chính thức của Meta, tra ngày 2026-12-05; phải kiểm tra lại theo tài liệu và bảng giá mới nhất khi kết nối. Cùng nội dung này có trong trang, ở nút biểu tượng trò chuyện trên thanh công cụ.

| Loại tài khoản | Khả năng |
| --- | --- |
| WhatsApp thông thường | Không có API chính thức. Hệ thống không đọc được tin nhắn và không tự trả lời được. |
| WhatsApp Business App | Ứng dụng điện thoại, có lời chào, tin nhắn vắng mặt, trả lời nhanh. Tự nó không có API. Có thể nối cùng số vào Cloud API qua "Coexistence" bằng Embedded Signup của đối tác. |
| Business Platform (Cloud API) | API chính thức. Nhận tin nhắn mới qua webhook, gửi trả lời qua API. |

- **Loại tin nhắn đọc được:** Cloud API đẩy qua webhook các tin nhắn văn bản, đa phương tiện và tin nhắn tương tác. Loại không hỗ trợ được báo dưới dạng "unsupported".
- **Lịch sử trò chuyện:** Cloud API không đọc được lịch sử có sẵn trên điện thoại. Chỉ khi kết nối theo kiểu Coexistence và doanh nghiệp đồng ý chia sẻ thì đồng bộ được tin nhắn của 6 tháng gần nhất, và phải đồng bộ trong 24 giờ sau khi kết nối. Vì vậy không cam kết đọc toàn bộ lịch sử.
- **Nhận và trả lời:** Tin nhắn mới đến qua webhook. Trong 24 giờ kể từ tin nhắn gần nhất của khách hàng (customer service window) được trả lời tự do. Ở chế độ Coexistence, tin nhắn gửi từ ứng dụng điện thoại được báo về qua webhook `smb_message_echoes`.
- **Chủ động gửi tin:** Ngoài cửa sổ 24 giờ chỉ gửi được template đã được Meta duyệt (marketing, utility, authentication) và phải có opt-in của khách hàng. Số người nhận bị giới hạn theo messaging limit ở cấp business portfolio; muốn mở rộng cần xác minh doanh nghiệp.
- **Tài khoản và quyền cần có:** Meta business portfolio, tài khoản WhatsApp Business, một số điện thoại đăng ký trên nền tảng, ứng dụng Meta developer và access token, địa chỉ webhook HTTPS công khai. Coexistence cần đi qua đối tác (Solution Partner hoặc Tech Provider).
- **Chi phí:** Tính theo từng tin nhắn, theo loại và theo quốc gia người nhận; chỉ tính tin doanh nghiệp gửi cho người dùng. Template marketing và authentication tính phí theo tin. Với tin nhắn service và template utility gửi trong cửa sổ 24 giờ, hai trang của Meta đang nói khác nhau: trang mới ghi tính phí theo tin từ 2026-10-01, trang cũ vẫn ghi miễn phí. Lấy bảng giá chính thức làm chuẩn khi kết nối. Tin gửi từ Business App không tính phí.

Cần bạn xác nhận trước khi kết nối: đang dùng loại tài khoản nào, có giữ ứng dụng điện thoại song song không, quốc gia của số điện thoại có hỗ trợ Coexistence không, và phạm vi tự động trả lời.

Nguồn:
- [Pricing on the WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)
- [Upcoming pricing updates for service and utility messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages)
- [Onboard WhatsApp Business app users](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users/)
- [smb_message_echoes webhook reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/smb_message_echoes/)
- [About the WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform)
- [Template fundamentals](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview)
- [WhatsApp webhooks](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview/)

## Chưa làm trong giai đoạn này

Quy trình n8n thật, API nghiệp vụ, triển khai máy chủ, chuyển đổi STEP, đo hình học và kết xuất GPU. Các việc này chỉ bắt đầu khi có yêu cầu "chuyển sang giai đoạn kết nối thật và triển khai".

Về máy chủ Tokyo: mới chỉ xác minh đăng nhập SSH được bằng người dùng `ubuntu` có sudo không cần mật khẩu. Cấu hình ổ đĩa, Docker và các thành phần khác chưa được đọc.
