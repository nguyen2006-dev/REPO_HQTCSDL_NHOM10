# Kịch bản demo trọn quy trình

## Chạy tự động trên Windows

Script `scripts/demo_contest.py` tạo cuộc thi **Thế giới qua ống kính phim**, nộp hai ảnh qua biểu mẫu, kiểm tra nhãn AI, duyệt bài, đợi lịch chấm, chấm theo ba tiêu chí, trao giải và công bố. Cuộc thi và ảnh được lưu trong cơ sở dữ liệu và kho ảnh đang cấu hình. Mỗi lần chạy tạo một cuộc thi và các tài khoản demo riêng.

Cần có SQL Server và user-secrets của website đã cấu hình. Từ thư mục chứa `FilmContest.sln`, chạy các lệnh sau nếu dịch vụ demo chưa chạy. Có thể dùng môi trường ảo hiện có bằng cách thay đường dẫn `$demoPython`.

```powershell
python -m venv .venv
$demoPython = '.\.venv\Scripts\python.exe'
& $demoPython -m pip install -r ai-service/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
dotnet dev-certs https --trust
.\scripts\start-demo-services.ps1 -Python $demoPython
```

Chuẩn bị hai ảnh lưu trữ nếu máy chưa có. Ảnh thứ nhất của Ansel Adams và do Library of Congress lưu trữ. Ảnh thứ hai do phi hành đoàn Apollo 17 chụp và NASA ghi nguồn. Một số trường thông tin cuộn phim được nhập để minh họa biểu mẫu. [Library of Congress](https://www.loc.gov/resource/ppprs.00370/), [NASA](https://science.nasa.gov/resource/the-blue-marble/)

```powershell
$demoAssets = 'src/FilmContest.Web/App_Data/demo'
curl.exe -fLsS https://tile.loc.gov/storage-services/service/pnp/ppprs/00300/00370v.jpg -o "$demoAssets/manzanar.jpg"
curl.exe -fLsS https://images-assets.nasa.gov/image/as17-148-22727/as17-148-22727~medium.jpg -o "$demoAssets/blue-marble.jpg"
$env:PYTHONUTF8 = '1'
& $demoPython scripts/demo_contest.py https://localhost:7081 $demoAssets
```

Script dùng tài khoản quản trị hiện tại thông qua `FILM_DEMO_ADMIN_EMAIL` và `FILM_DEMO_ADMIN_PASSWORD` nếu có, hoặc lấy cấu hình bootstrap từ user-secrets. Nếu cấu hình bootstrap không khớp tài khoản đang có, có thể truyền `--sql-server 'lpc:localhost'` khi tài khoản Windows được cấp quyền gọi thủ tục cấp vai trò trên SQL Server cục bộ.

Khi chạy xong, mở đường dẫn kết quả được in sau `PASS`. Qua trang quản lý cuộc thi, chọn **Kiểm tra** ở từng bài để xem nhãn MobileNet và kiểm tra tương đồng dHash. Cấu hình demo gợi ý nhãn và hiển thị `Unavailable` cho detector. Để dùng detector với dữ liệu thật, cấu hình theo [hướng dẫn dịch vụ AI](../ai-service/README.md).

## Trình bày thủ công

Để hiển thị nhãn AI đã lưu ngay dưới bảng điểm công khai của một cuộc thi demo, thêm mục `Demo` từ [cấu hình mẫu](demo-settings.example.json) vào `src/FilmContest.Web/appsettings.Development.json`. Đặt `PublicAiContestId` bằng mã cuộc thi demo đã công bố. Nếu đã đối chiếu ảnh thủ công, cập nhật `ReviewedTags` theo mã cuộc thi và mã bài dự thi của bạn. Khởi động lại website để xem phần này ở môi trường Development.

Chuẩn bị: database đã tạo, website chạy, 4 tài khoản riêng có đúng vai trò. Dùng cửa sổ trình duyệt riêng từng người. Người dự thi chuẩn bị JPEG/PNG hợp lệ và thông tin cuộn phim. Dữ liệu AI cần endpoint thật nếu muốn demo kết quả detector; nếu không, trình bày Unavailable đúng thực trạng.

1. Admin: đăng nhập, mở /Admin, cho thấy danh sách vai trò, danh mục Kodak/Ilford/Fujifilm, settings và audit. Đăng ký trước các user còn lại rồi cấp Organizer/Judge. Đổi Banner và xem trang chủ.
2. Organizer: tạo cuộc thi “Ánh sáng trên phim”, hạng mục Đời sống, giới hạn 2 ảnh/người; nhận bài từ 5 phút trước đến vài phút sau hiện tại (UTC). Thêm Giải Nhất khi còn Draft; thể lệ ghi giải thưởng và quyền sử dụng ảnh.
3. Cho thấy tiêu chí mặc định 0.3/0.4/0.3. Nếu muốn tiêu chí riêng, xóa bộ và nhập lại có tổng bằng 1. Cấu hình lịch chấm sau hạn nhận bài. Mở cuộc thi.
4. Participant: mở chi tiết, đăng ký. Quản lý cuộn phim: tên “Cuộn 01”, chọn film stock, ISO, máy, lens, khổ, lab. Nộp ảnh với số khung 1, tiêu đề, địa điểm, scan và mã âm bản tùy chọn. Kiểm tra trạng thái Pending.
5. Thử gửi cùng ảnh để minh họa UNIQUE hash, hoặc vượt số lượng. Không cần cố gây lỗi mọi tình huống trong một demo.
6. Organizer: mở Kiểm tra, xem ảnh và metadata, AI checks, duyệt kèm lý do. Nếu provider chưa cấu hình, nói rõ không có kết quả detector, không gọi Unavailable là ảnh thật.
7. Sau hạn và tới lịch chấm: bấm Bắt đầu chấm. Nếu chưa đủ điều kiện, giải thích lỗi; không chỉnh đồng hồ hệ thống. Phân công bài Approved cho Judge ở vòng 1.
8. Judge: mở Bàn chấm thi; xem ảnh và thông số (không lộ tên tác giả trong màn chấm); nhập điểm từng tiêu chí, lưu, sau cùng xác nhận hoàn tất. Ví dụ 8 / 9 / 7 → 8×0.3+9×0.4+7×0.3=8.1.
9. Organizer: kiểm tra phân công đã Finalized; đóng vòng. Nếu cần demo nhiều vòng, tạo vòng tiếp theo, phân công lại, chấm và đóng; điểm cuối lấy vòng có số lớn nhất, không cộng mọi vòng.
10. Chọn giải và bài được trao, kiểm tra rồi công bố. Trang kết quả hiển thị hạng; triển lãm hiển thị ảnh đoạt giải và metadata.
11. Participant: mở Phản hồi, xem lý do duyệt và điểm/nhận xét sau công bố.
12. Organizer: xem báo cáo theo hạng mục và tải CSV. Admin: xem audit tạo cuộc thi/duyệt/công bố.
13. Với SSMS: trình bày FK, CHECK, UNIQUE, procedure usp_Submit/usp_Score, transaction và views; chạy tests/01_workflow.sql trên database thử nghiệm, giữ output thật để đưa vào báo cáo.

Ảnh chụp minh chứng nên gồm: ERD, bảng dữ liệu, thủ tục và kết quả kiểm thử, các màn tạo/nộp/duyệt/chấm/kết quả/triển lãm. Không chụp connection string, API key hoặc mật khẩu vào báo cáo.
