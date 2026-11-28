# ponytail: 툴팁 self-check. run: python src/test_tooltip.py
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtWidgets import QApplication, QPushButton

import main as m
from database import MemoDatabase
from theme import apply as A
from theme import widgets as W
import database

database.APP_DIR = Path(tempfile.mkdtemp())  # 아이콘 캐시가 실제 데이터 폴더에 생기지 않게 한다

app = QApplication([])
A.apply_theme(app, "light")
tips = W.install_tooltips(app)
tip = tips.tip


def hover(widget) -> None:
    app.sendEvent(widget, QHelpEvent(QEvent.Type.ToolTip, QPoint(1, 1), widget.mapToGlobal(QPoint(1, 1))))


button = QPushButton("x")
button.setToolTip("새 메모")
button.show()
hover(button)
assert tip.isVisible() and tip.label.text() == "새 메모"
app.sendEvent(button, QEvent(QEvent.Type.Leave))
assert not tip.isVisible(), "벗어나면 바로 사라진다"

db = MemoDatabase(Path(tempfile.mkdtemp()) / "t.db")
long_memo = db.create("아주 긴 제목 " * 20, "", "blue")
short_memo = db.create("짧음", "", "blue")
win = m.SlideMemoWindow(db)
win.show()
app.processEvents()

short = m.MemoTabButton(short_memo, win)
short.resize(40, 112)
short.show()
hover(short)
assert not tip.isVisible(), "다 보이는 제목은 띄우지 않는다"

for side, beside_left in (("right", True), ("left", False)):
    m.MemoTabButton.side = side
    tab = m.MemoTabButton(long_memo, win)
    tab.move(300 if beside_left else 10, 200)
    tab.resize(40, 112)
    tab.show()
    hover(tab)
    assert tip.isVisible() and tip.label.text() == long_memo.title.strip()
    mar = W._FLOAT_MARGINS
    rect = tab.mapToGlobal(QPoint(0, 0))
    face_left = tip.x() + mar.left()
    face_right = tip.x() + tip.width() - mar.right()
    if beside_left:
        assert face_right == rect.x() - 8, (face_right, rect.x())
    else:
        assert face_left == rect.x() + 40 + 8, (face_left, rect.x())
    tips.hide_tip()
m.MemoTabButton.side = "right"

# 배지: 아이콘 아래 2/3를 가리지 않는다
db.soft_delete(short_memo.id)
win._update_trash_btn()
badge, btn = win._trash_badge, win.trash_btn
icon_top = btn.geometry().center().y() - m.BAR_ICON // 2
assert badge.geometry().bottom() + 1 <= icon_top + m.BAR_ICON // 3
# 툴팁 창은 클릭이 통과한다
assert tip.windowFlags() & Qt.WindowType.WindowTransparentForInput
# 가이드 말풍선이 떠 있으면 툴팁을 띄우지 않고, 가이드가 시작되면 떠 있던 툴팁을 닫는다
hover(button)
assert tip.isVisible()
win.start_guide("bar")
assert not tip.isVisible(), "가이드가 시작되면 툴팁을 닫는다"
hover(button)
assert not tip.isVisible(), "가이드 중에는 툴팁을 띄우지 않는다"
# 말풍선은 숨긴 뒤에 다음 단계로 바꾼다 (잔상 방지), 창 여백은 바를 덮지 않는다
hides = []
_hide = win._guide.hide
win._guide.hide = lambda: (hides.append(1), _hide())[1]
win._guide.next_btn.click()
assert hides, "단계를 바꿀 때 먼저 숨기지 않았다"
win._finish_guide()
win.expand()
hover(button)
assert tip.isVisible()
win.collapse()
assert not tip.isVisible(), "접으면 툴팁을 닫는다"
# 같은 위젯에 여러 번 띄워도 '지워지면 숨기기' 연결은 하나만 붙는다 (끌 때 15번 나던 예외)
fresh = QPushButton("y")
fresh.setToolTip("y")
fresh.show()
hover(fresh)
app.sendEvent(fresh, QEvent(QEvent.Type.Leave))
once = fresh.receivers(fresh.destroyed)
for _ in range(3):
    hover(fresh)
    app.sendEvent(fresh, QEvent(QEvent.Type.Leave))
assert fresh.receivers(fresh.destroyed) == once, (once, fresh.receivers(fresh.destroyed))
# 끌 때: 툴팁 창을 지운 뒤 툴팁을 띄웠던 위젯이 지워져도 예외가 나지 않는다
# (2.2.1은 이 예외로 Qt6Core.dll c0000409로 꺼졌다)
errors = []
sys.excepthook = lambda *e: errors.append(e[0].__name__)
hover(button)
tips.dispose()
QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
button.deleteLater()
QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
assert not errors, errors
print("tooltip OK", flush=True)
os._exit(0)
