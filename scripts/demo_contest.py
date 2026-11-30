"""Exercise a complete FilmRoom contest using the site's MVC forms."""

import argparse
import csv
import html
import http.cookiejar
import io
import json
import os
import re
import secrets
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path


TOKEN = r'name="__RequestVerificationToken"[^>]*value="([^"]+)"'
SUCCESS = 'role="status"'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def capture(pattern, page):
    match = re.search(pattern, page, re.S)
    require(match is not None, f"Expected HTML element missing: {pattern}")
    return match[1]


def select_id(page, field, label):
    options = capture(r'<select\b[^>]*name="' + field + r'"[^>]*>(.*?)</select>', page)
    for value, text in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', options):
        if label in html.unescape(text):
            return int(value)
    raise RuntimeError(f"Option missing: {field} / {label}")


class Site:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def request(self, path, data=None, headers=None):
        request = urllib.request.Request(self.base + path, data, headers or {})
        with self.opener.open(request, timeout=60) as response:
            return response.geturl(), response.headers, response.read()

    def get(self, path):
        return self.request(path)[2].decode("utf-8")

    def post(self, action, source, fields, photo=None, verify_saved=True):
        fields = {**fields, "__RequestVerificationToken": capture(TOKEN, self.get(source))}
        headers = {}
        if photo is None:
            data = urllib.parse.urlencode(fields).encode()
        else:
            boundary = secrets.token_hex(16)
            parts = [
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                for key, value in fields.items()
            ]
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="Photo"; filename="{photo.name}"\r\n'
                'Content-Type: image/jpeg\r\n\r\n'.encode()
            )
            parts.extend((photo.read_bytes(), f"\r\n--{boundary}--\r\n".encode()))
            data = b"".join(parts)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        url, _, raw = self.request(action, data, headers)
        page = raw.decode("utf-8")
        error = re.search(r'<div class="alert error" role="alert">(.*?)</div>', page, re.S)
        require(error is None, f"{action}: " + (html.unescape(error[1]) if error else ""))
        if verify_saved:
            require(SUCCESS in page, f"{action} did not confirm a save (landed at {url})")
        return urllib.parse.urlsplit(url).path, page

    def login(self, email, password):
        self.post("/Account/Login", "/Account/Login", {"Email": email, "Password": password},
                  verify_saved=False)
        require(any(cookie.name == "film_token" for cookie in self.cookies), "Login failed")


def assign_demo_role(server, email, role):
    require(re.fullmatch(r"film-demo-(organizer|judge)-[0-9a-f-]+@example\.invalid", email)
            and role in {"Organizer", "Judge"}, "Invalid demo account")
    query = f"""
    SET NOCOUNT ON;
    DECLARE @Admin int=(SELECT MIN(UserId) FROM dbo.Users WHERE Role='Admin' AND Active=1);
    DECLARE @User int=(SELECT UserId FROM dbo.Users WHERE Email='{email}' AND Role='Participant');
    IF @Admin IS NULL OR @User IS NULL THROW 52000, 'Demo account or active admin missing', 1;
    EXEC dbo.usp_ChangeUser @Admin,@User,'{role}',1;
    SELECT @User;
    """
    result = subprocess.run(
        ["sqlcmd", "-S", server, "-E", "-C", "-d", "FilmContest", "-h", "-1", "-W", "-b", "-Q", query],
        capture_output=True, check=True, text=True,
    )
    return int(result.stdout.strip())


def run(base, asset_dir, credentials, sql_server):
    if not sql_server:
        admin = Site(base)
        admin.login(credentials["Bootstrap:AdminEmail"], credentials["Bootstrap:AdminPassword"])
        admin.get("/Admin")
    suffix = datetime.now(timezone.utc).strftime("%y%m%d-%H%M%S") + "-" + secrets.token_hex(2)

    entries = [
        ("manzanar.jpg", "Mùa thu hoạch dưới chân núi", "Ansel Adams · Library of Congress",
         "Manzanar, California", "LC-DIG-ppprs-00370", "Large format", (9, 9.5, 8),
         ("Các lớp tiền cảnh và dãy núi cân đối.", "Cảnh thu hoạch thể hiện rõ câu chuyện.",
          "Bản số hóa giữ được chi tiết vùng sáng và tối.")),
        ("blue-marble.jpg", "Trái Đất xanh qua ống kính Apollo 17", "NASA Johnson Space Center",
         "Quỹ đạo hướng về Mặt Trăng", "AS17-148-22727", "70mm", (8, 8.5, 7.5),
         ("Chủ thể nổi bật trên nền tối.", "Góc nhìn từ Apollo 17 làm rõ chủ đề.",
          "Các dải mây và bề mặt Trái Đất hiện rõ.")),
    ]
    accounts = [
        ("organizer", "Ban tổ chức demo", "Organizer"),
        ("judge", "Giám khảo demo", "Judge"),
        ("manzanar", entries[0][2], "Participant"),
        ("apollo", entries[1][2], "Participant"),
    ]
    sessions = {}
    user_ids = {}
    for label, name, role in accounts:
        email = f"film-demo-{label}-{suffix}@example.invalid"
        password = secrets.token_urlsafe(24)
        site = Site(base)
        site.post("/Account/Register", "/Account/Register",
                  {"Name": name, "Email": email, "Password": password})
        if role != "Participant":
            if sql_server:
                user_id = assign_demo_role(sql_server, email, role)
            else:
                page = admin.get("/Admin")
                user_id = int(capture(re.escape(email) + r'.*?name="id" type="hidden" value="(\d+)"', page))
                admin.post("/Admin/UserRole", "/Admin", {"id": user_id, "role": role, "active": "true"})
            user_ids[label] = user_id
        site.login(email, password)
        sessions[label] = site

    organizer, judge = sessions["organizer"], sessions["judge"]
    close = datetime.now(timezone.utc) + timedelta(seconds=75)
    judging_start = close + timedelta(seconds=2)
    title = f"Thế giới qua ống kính phim · Demo {suffix}"
    rules = (
        "Cuộc thi mẫu dành cho ảnh chụp trên phim về con người, thiên nhiên và không gian. "
        "Mỗi người tối đa một ảnh JPEG/PNG. Điểm theo thang 10, với bố cục 30%, "
        "sáng tạo và câu chuyện 40%, kỹ thuật ảnh phim 30%. "
        "Giải Nhất và Giải Nhì là chứng nhận minh họa. Ảnh demo lấy từ Library of Congress "
        "và NASA, tên tác giả hoặc đơn vị được ghi theo nguồn. Một số thông tin cuộn phim "
        "là dữ liệu nhập mẫu. AI gợi ý nhãn và hỗ trợ rà soát ảnh. Giám khảo chấm điểm. "
        "Nguồn ảnh: loc.gov/resource/ppprs.00370 và science.nasa.gov/resource/the-blue-marble."
    )

    def timestamp(value):
        return value.replace(tzinfo=None).isoformat(timespec="seconds")

    manage, _ = organizer.post("/Organizer/Create", "/Organizer/Create", {
        "Title": title, "Rules": rules, "Category": "Thế giới qua ảnh phim", "MaxEntries": 1,
        "Opens": timestamp(close - timedelta(minutes=5)), "Closes": timestamp(close),
    })
    contest = int(capture(r"^/Organizer/Manage/(\d+)$", manage))
    print(f"Contest #{contest}: {title}", flush=True)
    for award in ("Giải Nhất", "Giải Nhì"):
        organizer.post("/Organizer/Configure", manage, {"id": contest, "operation": "award", "name": award})
    organizer.post("/Organizer/Schedule", manage, {
        "id": contest, "start": timestamp(judging_start), "end": timestamp(close + timedelta(hours=3)),
    })
    organizer.post("/Organizer/Open", manage, {"id": contest})

    submissions = []
    for account, entry in zip(("manzanar", "apollo"), entries, strict=True):
        filename, name, credit, location, reference, format_name, _, _ = entry
        participant = sessions[account]
        detail = f"/Contests/Detail/{contest}"
        participant.post("/Contests/Register", detail, {"id": contest})
        rolls = participant.get("/Studio/Rolls")
        stock = int(capture(r'<select name="StockId">\s*<option value="(\d+)"', rolls))
        participant.post("/Studio/AddRoll", "/Studio/Rolls", {
            "Name": "Cuộn phim demo", "StockId": stock, "ISO": 200, "Format": format_name,
            "Camera": "Hasselblad Apollo 70mm" if account == "apollo" else "Máy ảnh phim khổ lớn",
            "Lens": "Dữ liệu minh họa", "Lab": credit,
        })
        form = f"/Studio/Submit/{contest}"
        fields = participant.get(form)
        _, studio = participant.post("/Studio/Submit", form, {
            "ContestId": contest, "Title": name, "FrameNumber": 1, "Location": location,
            "CategoryId": select_id(fields, "CategoryId", "Thế giới qua ảnh phim"),
            "RollId": select_id(fields, "RollId", "Cuộn phim demo"),
            "ScanSpecs": f"Bản số hóa lưu trữ của {credit}", "NegativeReference": reference,
        }, photo=asset_dir / filename)
        submissions.append(int(capture(r"/Studio/Feedback/(\d+)", studio)))

    for submission in submissions:
        review = f"/Organizer/Review/{submission}"
        page = organizer.get(review)
        for check in ("Similarity", "GeneratedImage", "Tags"):
            status = capture(r'<span class="badge">([^<]+)</span><h3>' + check + r"</h3>", page)
            allowed = {"Clear", "Flagged"}
            if check == "GeneratedImage" and "Dịch vụ hiện chỉ gợi ý nhãn ảnh." in html.unescape(page):
                allowed.add("Unavailable")
            require(status in allowed, f"{check} failed on submission #{submission}: {status}")
        tags = html.unescape(capture(r"<h3>Tags</h3><p>([^<]+)</p>", page))
        print(f"Submission #{submission} AI tags: {tags}", flush=True)
        organizer.post("/Organizer/Review", review, {
            "id": submission, "decision": "Approved",
            "reason": "Đã đối chiếu bản số hóa với ảnh lưu trữ và kiểm tra thông tin nguồn.",
        })

    delay = (judging_start - datetime.now(timezone.utc)).total_seconds()
    if delay > 0:
        print(f"Waiting {delay:.0f}s for the scheduled judging window.", flush=True)
        time.sleep(delay + 1)
    _, page = organizer.post("/Organizer/Start", manage, {"id": contest})
    round_id = select_id(page, "round", "Vòng chung kết")
    for submission, entry in zip(submissions, entries, strict=True):
        organizer.post("/Organizer/Assign", manage, {
            "id": contest, "round": round_id, "submission": submission, "judge": user_ids["judge"],
        })
        assignment = int(capture(r"/Judge/Entry/(\d+)", judge.get("/Judge")))
        form = f"/Judge/Entry/{assignment}"
        criteria = re.findall(
            r'<input name="criterion" type="hidden" value="(\d+)"\s*/>\s*<h3>([^<]+)',
            judge.get(form),
        )
        scores = dict(zip(("Bố cục", "Sáng tạo và câu chuyện", "Kỹ thuật ảnh phim"),
                          zip(entry[-2], entry[-1], strict=True), strict=True))
        require(len(criteria) == len(scores), "Unexpected judging criteria")
        for criterion, label in criteria:
            score, comment = scores[html.unescape(label).split(" · ")[0]]
            judge.post("/Judge/Score", form, {
                "assignment": assignment, "criterion": criterion, "score": score, "comment": comment,
            })
        judge.post("/Judge/FinalizeScore", form, {"id": assignment})

    _, page = organizer.post("/Organizer/RoundAction", manage, {
        "id": contest, "round": round_id, "operation": "close",
    })
    for award, submission in zip(("Giải Nhất", "Giải Nhì"), submissions, strict=True):
        organizer.post("/Organizer/Award", manage, {
            "id": contest, "award": select_id(page, "award", award), "submission": submission,
        })
    _, published = organizer.post("/Organizer/Publish", manage, {"id": contest})
    require('<span class="badge">Published</span>' in published, "Contest did not publish")

    visitor = Site(base)
    results = f"/Contests/Results/{contest}"
    result_page = html.unescape(visitor.get(results))
    archive = html.unescape(visitor.get("/Home/Archive"))
    raw_csv = organizer.request(f"/Organizer/Export/{contest}")[2]
    rows = list(csv.DictReader(io.StringIO(raw_csv.decode("utf-8-sig"))))
    require(len(rows) == len(entries), "Incorrect number of rows in ranking")
    for index, (entry, submission, row, score, account) in enumerate(
        zip(entries, submissions, rows, (Decimal("8.90"), Decimal("8.05")), ("manzanar", "apollo"), strict=True),
        start=1,
    ):
        require(row["Title"] == entry[1] and int(row["Position"]) == index
                and Decimal(row["TotalScore"]) == score, "Incorrect ranking or weighted score")
        require(entry[1] in result_page and entry[1] in archive, "Published entry missing")
        _, headers, image = visitor.request(f"/Assets/Photo/{submission}")
        require(headers.get_content_type() == "image/jpeg" and image.startswith(b"\xff\xd8"), "Public image missing")
        feedback = html.unescape(sessions[account].get(f"/Studio/Feedback/{submission}"))
        require(entry[-1][0] in feedback, "Published judge feedback missing")
        print(f"Rank {index}: {entry[1]} — {score}/10", flush=True)
    print(f"PASS: {base}{results}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("asset_dir", type=Path)
    parser.add_argument("--sql-server", help="Use Windows SQL authentication via sqlcmd to assign demo roles")
    args = parser.parse_args()
    for filename in ("manzanar.jpg", "blue-marble.jpg"):
        require((args.asset_dir / filename).is_file(), f"Missing input photo: {filename}")
    credentials = {
        "Bootstrap:AdminEmail": os.environ.get("FILM_DEMO_ADMIN_EMAIL"),
        "Bootstrap:AdminPassword": os.environ.get("FILM_DEMO_ADMIN_PASSWORD"),
    }
    if not args.sql_server and not all(credentials.values()):
        user_secrets = Path(os.environ["APPDATA"]) / "Microsoft/UserSecrets/filmcontest-local/secrets.json"
        credentials = json.loads(user_secrets.read_text(encoding="utf-8-sig"))
    run(args.base_url, args.asset_dir, credentials, args.sql_server)
