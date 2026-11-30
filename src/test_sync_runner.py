# ponytail: 앱에 붙은 동기화 self-check — 고치면 올라가고 받은 변경이 열린 메모에 반영되는지, 경고 단추,
# 트레이 항목, 동기화 탭, 휴지통 비우기. 폴더 하나를 Drive처럼 쓴다. 임시 폴더만. run: python src/test_sync_runner.py
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
tmp = Path(tempfile.mkdtemp())
import database  # noqa: E402

database.APP_DIR, database.IMAGES_DIR = tmp, tmp / "images"
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import main as M  # noqa: E402
from database import MemoDatabase  # noqa: E402
from sync import runner  # noqa: E402
from sync.engine import Syncer  # noqa: E402
from sync.local_folder import LocalFolderTransport  # noqa: E402
from sync.store import SyncStore  # noqa: E402

runner.PUSH_QUIET_S = 1     # 시험: 1초 조용하면 올린다
runner.FOLLOW_UP_S = 2
app = QApplication([])
drive = tmp / "drive"


def pump(until, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.05)
    return False


# 이 PC: 창 + 컨트롤러(작업 줄). 연결은 이미 된 것으로 둔다
db = MemoDatabase(tmp / "me.db")
SyncStore(db.conn).connect("me@example.com")
db.set_setting_str("sync_account_email", "me@example.com")
first = db.create("처음 메모", "<p>안녕</p>")
win = M.SlideMemoWindow(db)
ctl = runner.SyncController(db, lambda store: LocalFolderTransport(drive), available=True)
win.attach_sync(ctl)
win.show()
win._load_memo(db.get(first.id))
win.expand()
cycles = []
ctl.cycle_finished.connect(cycles.append)
assert pump(lambda: cycles), "켠 직후 한 번 동기화"
assert ctl.status == "ok" and ctl.last_ok_ms() > 0
assert any(p.name.startswith("dev_") for p in drive.iterdir())

# 다른 PC (작업 줄 없이 직접)
other_db = MemoDatabase(tmp / "other.db")
other = SyncStore(other_db.conn)
other.connect("me@example.com")
other_sync = Syncer(other, LocalFolderTransport(drive), "다른 PC")
other_sync.sync()
assert other_db.list_all()[0].content == "<p>안녕</p>"

# ----- 이 PC에서 고치면 1초 조용한 뒤 올라가고, 12초(시험 2초) 뒤 한 번 더 확인한다 -----
n = len(cycles)
win.editor.setHtml("<p>이 PC에서 고침</p>")
win.save_now()
assert pump(lambda: len(cycles) > n), "고친 뒤 올리기"
assert cycles[-1]["pushed"], "올릴 것이 있었다"
assert pump(lambda: len(cycles) > n + 1, 6), "올린 직후 한 번 더 확인"
assert not cycles[-1]["pushed"]
other_sync.sync()
assert "이 PC에서 고침" in other_db.list_all()[0].content

# ----- 다른 PC에서 고친 것이 열린 메모에 반영된다 -----
other_db.update(other_db.list_all()[0].id, content="<p>다른 PC에서 고침</p>")
other_sync.sync()
n = len(cycles)
ctl.sync_now()
assert pump(lambda: len(cycles) > n)
assert win.editor.toPlainText() == "다른 PC에서 고침", win.editor.toPlainText()
received = db.get(first.id).content
win.save_now()
assert db.get(first.id).content == received, "받은 내용을 옛 내용으로 덮어쓰면 안 된다"

# 동기화하는 사이 이 PC에서도 고쳤다면: 받은 내용은 이전 버전에, 이 PC 내용은 지킨다
other_db.update(other_db.list_all()[0].id, content="<p>다른 PC 두 번째</p>")
other_sync.sync()
win.about_to_sync_saved = False
ctl.about_to_sync.disconnect(win._save_before_sync)  # 저장 전에 동기화가 끝난 상황을 만든다
win.editor.setHtml("<p>동시에 이 PC에서</p>")
n = len(cycles)
ctl.sync_now()
assert pump(lambda: len(cycles) > n)
ctl.about_to_sync.connect(win._save_before_sync)
assert win.editor.toPlainText() == "동시에 이 PC에서"
assert "다른 PC 두 번째" in [v.content for v in db.list_versions(first.id)][0]
assert "이전 버전" in win._toast_lbl.message.text()

# 충돌 토스트 문구
win._show_sync_conflicts([(first.uid, True)])
assert win._toast_lbl.message.text().startswith("다른 PC에서 같은 메모를 고쳤어요. 이 PC에서 쓴 내용은 이전 버전에 남겼어요.")
win._show_sync_conflicts([(first.uid, False)])
assert win._toast_lbl.message.text().startswith("다른 PC에서 고친 내용은 이전 버전에 남겼어요.")
second = db.create("두 번째")
win._show_sync_conflicts([(first.uid, True), (second.uid, False)])
assert "겹친 메모가 2개" in win._toast_lbl.message.text()

# 확인이 필요한 알림은 저절로 사라지지 않고 닫기(×)가 있다. 닫으면 다음 알림이 뜬다 (9장 43)
assert win._toast_lbl.sticky and win._toast_lbl.close_btn.isVisible() and not win._toast_timer.isActive()
assert win._toast_lbl.close_btn.toolTip() == "닫기"
win._add_notice("too_big_local")  # 새 알림이 앞에 오고, 닫으면 남아 있던 알림이 다시 뜬다
assert "그림 하나가 너무 커서" in win._toast_lbl.message.text()
win._toast_lbl.close_btn.click()
assert "겹친 메모가 2개" in win._toast_lbl.message.text() and win._toast_lbl.isVisible(), "닫으면 남은 알림"
win._toast_lbl.close_btn.click()
assert not win._toast_lbl.isVisible() and not win._notices
from sync.settings_tab import recent_conflicts  # noqa: E402

assert {t for _, t, _ in recent_conflicts(db)} >= {"처음 메모", "두 번째"}, "최근에 겹친 메모에 남는다"
# 알려 주는 알림: 글자 수에 맞춰 최소 4초, 글자당 0.06초, 최대 10초
from memo_popups import toast_duration_ms  # noqa: E402

assert toast_duration_ms("") == 4000 and toast_duration_ms("짧음") == 4120 and toast_duration_ms("가" * 50) == 7000 and toast_duration_ms("가" * 500) == 10000
win._show_toast("메모를 휴지통으로 옮겼어요.")
assert not win._toast_lbl.sticky and win._toast_timer.isActive() and not win._toast_lbl.close_btn.isVisible()
win._toast_lbl.hide()

# ----- 바의 동기화 단추: 연결한 PC에서만, 평소 refresh-cw, 문제가 있으면 경고 (9장 42) -----
from sync.settings_tab import relative_time  # noqa: E402

ctl.status = "ok"
win._update_sync_button()
assert win.sync_btn.isVisible() and win.sync_btn.toolTip().startswith("지금 동기화 · 마지막 동기화: ")
order = [win.new_tab_btn, win.trash_btn, win.sync_btn, win.hide_btn]
layout = win.bar_group.layout()
assert sorted(order, key=layout.indexOf) == order, "새 메모 → 휴지통 → 동기화 → 숨기기"
for status in ("quota_full", "reconnect"):
    ctl.status = status
    win._update_sync_button()
    assert win.sync_btn.isVisible() and win.sync_btn.toolTip() == runner.STATUS_TEXT[status], status
ctl.status = "network"  # 1시간 전에는 평소 아이콘, 툴팁에만 알린다
win._update_sync_button()
assert win.sync_btn.toolTip().startswith("지금 동기화") and "인터넷이 돌아오면 이어서 맞출게요" in win.sync_btn.toolTip()
db.set_setting_str(runner.LAST_OK_KEY, str(int((time.time() - 7200) * 1000)))  # 2시간 동안 못 맞춤
win._update_sync_button()
assert win.sync_btn.toolTip() == runner.STATUS_TEXT["network"], "1시간이 넘으면 경고"
ctl.status = "ok"
db.set_setting_str(runner.LAST_OK_KEY, str(int(time.time() * 1000)))
# 맞추는 중: 아이콘이 돌고, 다시 눌러도 겹쳐 돌지 않는다
calls = []
real_sync_now = ctl.sync_now
ctl.sync_now = lambda: calls.append(1)
ctl.running = True
win._update_sync_button()
assert win._sync_spin.isActive() and win._sync_spin.interval() * 360 // 12 <= 1200, "한 바퀴 1초쯤"
win.sync_btn.click()
assert calls == [], "맞추는 중에는 다시 실행하지 않는다"
ctl.running = False
win._update_sync_button()
assert not win._sync_spin.isActive()
win.sync_btn.click()
assert calls == [1]
ctl.sync_now = real_sync_now
db.soft_delete(db.create("휴지통 시험").id)  # 빈 휴지통이면 안내 창이 떠서 멈춘다
win._enter_trash_mode()
assert not win.sync_btn.isVisible(), "휴지통에서는 숨긴다"
win._exit_trash_mode()

# ----- 트레이: 지금 동기화 + 마지막 동기화 -----
tray = M.make_tray_icon(win)
menu = tray.contextMenu()
menu.aboutToShow.emit()
texts = [a.text().split("\t")[0] for a in menu.actions() if a.isVisible()]
assert "지금 동기화" in texts and any(t.startswith("마지막 동기화: ") for t in texts), texts

# ----- 동기화 탭 -----
from settings_dialog import SettingsDialog  # noqa: E402

dlg = SettingsDialog(db, win, tab="sync")
tab = dlg._sync_tab
assert pump(lambda: hasattr(tab, "devices_box") and tab.devices_box.count() >= 3 and  # 이 PC 줄 + 구분선 + 다른 PC 줄
            not any("읽는 중" in w.text() for w in tab.findChildren(QLabel)))
labels = [w.text() for w in tab.findChildren(QLabel)]
buttons = [b.text() for b in tab.findChildren(QPushButton)]
assert "me@example.com" in labels and "이 PC" in labels and "다른 PC" in labels, labels
assert {"지금 동기화", "연결 끊기"} <= set(buttons), buttons
assert "쓰지 않는 PC로 정리" not in buttons and not any("동기화하지 않았어요" in t for t in labels), "방금 동기화한 PC는 그대로"
# 하루 넘게 동기화하지 않은 다른 PC: 흐리게 + 날짜 안내, 7일 넘으면 정리 단추. 이 PC 줄은 그대로 (9장 46)
from sync.settings_tab import idle_days  # noqa: E402

H, D = 3_600_000, 86_400_000
now_ms = int(time.time() * 1000)
assert idle_days({"is_self": False, "last_sync": now_ms - 23 * H}) == 0
assert idle_days({"is_self": False, "last_sync": now_ms - 3 * D - H}) == 3
assert idle_days({"is_self": True, "last_sync": now_ms - 30 * D}) == 0 and idle_days({"is_self": False, "last_sync": 0}) == 0
tab._fill_devices([{"device": "me", "name": "이 컴퓨터", "last_sync": now_ms - 30 * D, "is_self": True},
                   {"device": "b", "name": "삼일", "last_sync": now_ms - 3 * D - H, "is_self": False},
                   {"device": "c", "name": "여드레", "last_sync": now_ms - 8 * D, "is_self": False}])
rows = {w.text(): w for w in tab.findChildren(QLabel) if w.text() in ("이 컴퓨터", "삼일", "여드레")}
assert rows["삼일"].property("role") == "description" and rows["여드레"].property("role") == "description"
assert rows["이 컴퓨터"].property("role") is None, "이 PC 줄은 흐리게 하지 않는다"
notes = [w.text() for w in tab.findChildren(QLabel) if "동기화하지 않았어요" in w.text()]
assert notes == ["3일 동안 동기화하지 않았어요. 그 PC에서 '다시 연결해 주세요'가 떠 있을 수 있어요.",
                 "8일 동안 동기화하지 않았어요. 그 PC에서 '다시 연결해 주세요'가 떠 있을 수 있어요."], notes
assert [b.text() for b in tab.findChildren(QPushButton)].count("쓰지 않는 PC로 정리") == 1, "7일 넘은 PC에만"
# "이 PC" 줄은 Drive 기록(30일 전) 대신 이 PC가 실제로 마지막에 동기화를 끝낸 시각
self_lbl = tab._self_when[0]
assert self_lbl.text() == relative_time(tab.ctl.last_ok_ms()) != relative_time(now_ms - 30 * D), self_lbl.text()
db.set_setting_str(runner.LAST_OK_KEY, str(now_ms - 2 * H))
tab._refresh_status()
assert self_lbl.text() == relative_time(now_ms - 2 * H), "마지막 동기화가 바뀌면 이 PC 줄도 같이 바뀐다"
assert "최근에 겹친 메모" in labels and "처음 메모" in labels, "최근 7일 겹친 메모 목록"
# 겹친 메모 줄: 연결된 PC 목록과 같은 줄(제목 글자 + 시각). 동작은 테두리 있는 sm 보조 단추 (9장 50·51)
shows = [b for b in tab.findChildren(QPushButton) if b.text() == "이전 버전 보기"]
assert len(shows) == len(recent_conflicts(db)) >= 2
small = [b for b in tab.findChildren(QPushButton) if b.text() in ("이전 버전 보기", "쓰지 않는 PC로 정리", "지금 동기화")]
assert all(b.property("variant") == "secondary" and b.property("controlSize") == "sm" for b in small), "상자 안 동작은 sm 보조 단추"
# 묶음마다 둥근 상자 셋, 상자 안 줄은 구분선으로 나누고 줄 높이가 같다 (9장 51)
from PyQt6.QtWidgets import QFrame  # noqa: E402
from sync.settings_tab import ROW_HEIGHT  # noqa: E402
from theme import apply as A  # noqa: E402

A.apply_theme(app, "light")  # 높이는 QSS가 정한다
dlg.show()
app.processEvents()
boxes = [f for f in tab.findChildren(QFrame) if f.objectName() == "groupBox"]
assert len(boxes) == 3, len(boxes)
for box in boxes:
    rows = [box.layout().itemAt(i).widget() for i in range(box.layout().count())]
    assert all(w.property("role") == "line" for w in rows[1::2]), "줄 사이마다 구분선"
    one_line = [w for w in rows[0::2] if not any(lb.wordWrap() for lb in w.findChildren(QLabel))]
    assert one_line and {w.height() for w in one_line} == {ROW_HEIGHT}, (box, {w.height() for w in one_line})
assert all(b.height() == 24 for b in small), [b.height() for b in small]


# 연결 끊기: 연결된 PC 상자의 이 PC 줄 오른쪽 끝, 빨간 테두리 sm 단추 하나. 목록을 읽는 중이거나 못 읽어도 있다 (9장 52)
def disconnect_buttons():
    found = []
    for i in range(tab.devices_box.count()):
        w = tab.devices_box.itemAt(i).widget()
        found += [(w, b) for b in w.findChildren(QPushButton) if b.text() == "연결 끊기"]
    return found


(row, off), = disconnect_buttons()
assert "이 컴퓨터" in [lb.text() for lb in row.findChildren(QLabel)], "이 PC 줄에"
assert off.property("variant") == "dangerOutline" and off.property("controlSize") == "sm" and off.height() == 24
line_box = row.layout().itemAt(0).layout()
assert line_box.itemAt(line_box.count() - 1).widget() is off, "줄 오른쪽 끝"
outer_widgets = [tab.outer.itemAt(i).widget() for i in range(tab.outer.count())]
assert not [w for w in outer_widgets if isinstance(w, QPushButton) and w.text() == "연결 끊기"], "맨 아래 단추는 없다"
tab._fill_devices([], "PC 목록을 읽는 중이에요")
(row, off), = disconnect_buttons()
assert runner.default_pc_name() in [lb.text() for lb in row.findChildren(QLabel)], "읽는 중에도 이 PC 줄"
tab._fill_devices([{"device": "b", "name": "삼일", "last_sync": now_ms, "is_self": False}])
assert len(disconnect_buttons()) == 1, "목록에 이 PC가 없어도 이 PC 줄을 둔다"
dlg.hide()
assert not [b for b in tab.findChildren(QPushButton) if b.text() in ("처음 메모", "두 번째")], "제목을 단추로 두지 않는다"
opened = []
tab.open_versions = opened.append
shows[0].click()
assert opened == [recent_conflicts(db)[0][0]], "누르면 그 메모의 이전 버전 창"
from PyQt6.QtCore import Qt  # noqa: E402
from sync.settings_tab import _title_label  # noqa: E402

assert _title_label("").text() == "제목 없음" and _title_label("").property("role") == "description"
long_lbl = _title_label("아주 긴 제목 " * 20)
assert long_lbl.text().endswith("…") and long_lbl.toolTip() == "아주 긴 제목 " * 20
assert _title_label("<b>x</b>").textFormat() == Qt.TextFormat.PlainText
# PC 이름은 Windows 컴퓨터 이름을 글자로만 보여 준다 (바꾸는 칸이 없다)
from PyQt6.QtWidgets import QLineEdit  # noqa: E402

assert tab.pc_name_lbl.text() == runner.default_pc_name() and not tab.findChildren(QLineEdit)
assert any(not d["is_self"] and d["name"] == runner.default_pc_name() for d in other_sync.devices()), "다른 PC 목록에 이 PC가 컴퓨터 이름으로 보인다"

# 동기화·정보 탭은 [닫기]만, 일반·AI 탭은 [취소]·[저장하기]
dlg.show()
assert dlg._close_btn.isVisible() and not dlg._save_btn.isVisible() and not dlg._cancel_btn.isVisible()
dlg._tabs.setCurrentIndex(0)
assert dlg._save_btn.isVisible() and dlg._cancel_btn.isVisible() and not dlg._close_btn.isVisible()
dlg._tabs.setCurrentIndex(3)
assert dlg._close_btn.isVisible()
# 저장하지 않은 변경이 있으면 닫을 때 묻는다: [취소]면 그대로, [저장하지 않고 닫기]면 닫힘, [저장하고 닫기]면 저장
from PyQt6.QtCore import QTimer  # noqa: E402

from theme.widgets import AppDialog  # noqa: E402

old_opacity = db.get_setting_int("window_opacity", 100)
dlg._opacity_slider.setValue(70 if old_opacity != 70 else 80)
assert dlg.has_unsaved_changes()


def answer(text):
    def press():
        for w in app.topLevelWidgets():
            if isinstance(w, AppDialog) and w.isVisible() and w.head_label.text() == "저장하지 않은 변경이 있어요":
                next(b for b in w.findChildren(QPushButton) if b.text() == text).click()
    QTimer.singleShot(200, press)


answer("취소")
dlg.reject()
assert dlg.isVisible() and dlg.result() == 0, "취소하면 설정 창이 그대로"
answer("저장하지 않고 닫기")
dlg.reject()
assert not dlg.isVisible() and db.get_setting_int("window_opacity", 100) == old_opacity, "저장하지 않음"
dlg = SettingsDialog(db, win)
dlg.show()
dlg._opacity_slider.setValue(75)
answer("저장하고 닫기")
dlg.reject()
assert not dlg.isVisible() and db.get_setting_int("window_opacity", 100) == 75, "저장하고 닫음"
dlg = SettingsDialog(db, win)
dlg._opacity_slider.setValue(90)
dlg._discard()   # [취소]는 묻지 않고 버린다
assert db.get_setting_int("window_opacity", 100) == 75
db.set_setting_int("window_opacity", old_opacity)
dlg2 = SettingsDialog(db, None, tab="sync")   # 컨트롤러가 없거나 OAuth 설정이 없는 빌드
assert "이 빌드에서는 동기화를 쓸 수 없어요" in [w.text() for w in dlg2._sync_tab.findChildren(QLabel)]
dlg2.reject()

# 연결 끊기 확인 창: Drive 메모도 지우기를 체크했을 때만 빨간 위험 단추, 기본 포커스는 취소
from sync.settings_tab import _Ask  # noqa: E402

ask = _Ask("동기화를 끊을까요?", "설명", "끊기", "취소", None, check="Drive에 올린 메모도 지우기")
ask.check.toggled.connect(ask.set_danger)
assert ask.action_btn.property("variant") == "primary" and ask.action_btn.isDefault()
ask.check.setChecked(True)
assert ask.action_btn.property("variant") == "danger" and ask.cancel_btn.isDefault() and not ask.action_btn.isDefault()
ask.check.setChecked(False)
assert ask.action_btn.property("variant") == "primary" and ask.action_btn.isDefault()
ask.reject()

# ----- 휴지통 비우기: 한 번에 묶어 저장, 연결된 PC는 그림을 바로 지우지 않는다 -----
pic = database.IMAGES_DIR / "img_test.png"
pic.parent.mkdir(parents=True, exist_ok=True)
pic.write_bytes(b"png")
ids = [db.create(f"버릴 {i}", f'<p><img src="{pic.as_posix()}"></p>').id for i in range(50)]
for i in ids:
    db.soft_delete(i)
M.confirm = lambda *a, **k: True
win._enter_trash_mode()
win._empty_trash()
assert db.count_trashed() == 0 and pic.exists(), "연결된 PC는 그림을 180일 정리에 맡긴다"
ctl.shutdown()
win.sync = None
db.soft_delete(db.create("또 버릴", f'<p><img src="{pic.as_posix()}"></p>').id)
win._enter_trash_mode()
win._empty_trash()
assert not pic.exists(), "연결하지 않은 PC는 지금처럼 바로 지운다"

win._quitting = True
win.close()
other_db.close()
shutil.rmtree(tmp, ignore_errors=True)
tray.hide()
print("sync runner OK", flush=True)
# 실제 앱처럼 정상 종료한다. os._exit로 끝내면 받은 변경으로 문서를 다시 그린 뒤에는 Qt 객체가 살아 있는 채
# 프로세스가 끊겨 접근 오류가 기록됐다(종료 코드는 0). 앱의 종료 경로(main)와 같이 감시자를 떼고 나간다.
app.quit()
from theme import apply as theme_apply  # noqa: E402

theme_apply.release_watchers()
sys.exit(0)
