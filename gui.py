import sys
import random
from pathlib import Path
import re

from PIL import Image, ImageFont, ImageOps
from PIL.ImageQt import ImageQt, fromqimage
from PySide6.QtCore import Qt, QThread, Signal, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QPixmap, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QInputDialog, QHBoxLayout, QLabel, QSpinBox,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter,
    QVBoxLayout, QWidget, QSlider, QGridLayout,
)

from main import Writing, CELL_STEP, SAMPLE_CHARS, extract_from_green_boxes, render_pages

from photo_fonts import import_sheets, load_bank

ROOT = Path(__file__).resolve().parent


class Job(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        try:
            self.done.emit(self.function())
        except Exception as exc:
            self.error.emit(str(exc))


class Editor(QPlainTextEdit):
    image_pasted = Signal(object)

    def insertFromMimeData(self, mime):
        if mime.hasImage():
            self.image_pasted.emit(fromqimage(mime.imageData()).copy())
        else:
            super().insertFromMimeData(mime)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Рукопися")
        self.resize(1140, 760)
        self.settings = QSettings("Rukopisya", "Editor")
        self.job = None
        self.pages = []
        self.index = 0
        self.revision = 0
        self.seed = random.getrandbits(64)
        self.preview_job = None
        self.timer = QTimer(self, singleShot=True, interval=350)
        self.timer.timeout.connect(self.render)
        self.busy_controls = []
        self.samples = {}
        split = QSplitter()
        self.setCentralWidget(split)
        left = QWidget()
        edit = QVBoxLayout(left)
        edit.setContentsMargins(24, 24, 24, 20)
        edit.setSpacing(10)
        self.heading(edit, "Рукопися")
        edit.addWidget(QLabel("Текст"))
        self.editor = Editor()
        paste = QKeySequence(QKeySequence.StandardKey.Paste).toString(QKeySequence.SequenceFormat.NativeText)
        self.editor.setPlaceholderText(f"Пишите здесь или вставьте скриншот через {paste}…")
        self.editor.setPlainText(self.settings.value("draft", ""))
        self.editor.image_pasted.connect(self.ocr)
        edit.addWidget(self.editor, 1)
        tools = QHBoxLayout()
        edit.addLayout(tools)
        self.button(tools, "Фото → текст", self.open_photo)
        self.button(tools, "Таблица", self.insert_table)
        self.button(tools, "Формула", self.insert_formula)
        edit.addWidget(QLabel("Шрифт"))
        font_row = QHBoxLayout()
        edit.addLayout(font_row)
        self.fonts = QComboBox()
        self.fonts.addItem("Системный курсив", "")
        self.fonts.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        font_row.addWidget(self.fonts, 1)
        for path in self.settings.value("fonts", [], type=list):
            if Path(path).is_file():
                self.fonts.addItem(Path(path).stem, path)
        sample_path = ROOT / "filled_1.jpg"
        if sample_path.is_file():
            self.fonts.addItem("Буквы с листа образцов", "@samples")
        self.profile_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)) / "Rukopisya" / "profiles"
        bundled = ROOT / "sample-handwriting.png"
        default_font = ""
        if bundled.is_file():
            default_font = "@bundled"
            self.fonts.addItem("Почерк с трёх листов", default_font)
        for profile in sorted(self.profile_dir.glob("*.png")):
            try:
                with Image.open(profile) as atlas:
                    self.fonts.addItem(atlas.info["profile"], "@photo:" + str(profile))
            except (OSError, KeyError):
                continue
        self.fonts.setCurrentIndex(max(0, self.fonts.findData(self.settings.value("selected", default_font))))
        self.button(font_row, "Файл шрифта…", self.choose_font)
        self.button(edit, "Добавить почерк с фото…", self.import_photos)
        settings = QHBoxLayout()
        edit.addLayout(settings)
        self.formats = QComboBox()
        self.background = QComboBox()
        self.formats.addItems(["А4", "А5", "А4 горизонтально", "Свой размер", "По тексту"])
        self.background.addItems(["Клетка", "Линейка", "Точки", "Белый", "Кремовый"])
        for title, combo in [("Лист", self.formats), ("Фон", self.background)]:
            column = QVBoxLayout()
            settings.addLayout(column, 1)
            column.addWidget(QLabel(title))
            column.addWidget(combo)
            combo.setCurrentText(self.settings.value(title, combo.currentText()))
        self.dimensions = QWidget()
        dims = QHBoxLayout(self.dimensions)
        dims.setContentsMargins(0, 0, 0, 0)
        self.inputs = []
        for key, value in [("Ширина", 1654), ("Высота", 2339)]:
            field = QSpinBox()
            field.setRange(480, 5000)
            field.setValue(int(self.settings.value(key, value)))
            field.setSuffix(" px")
            field.setAccessibleName(key)
            dims.addWidget(field)
            field.valueChanged.connect(self.changed)
            self.inputs.append(field)
        edit.addWidget(self.dimensions)
        self.formats.currentIndexChanged.connect(self.changed)
        self.background.currentIndexChanged.connect(self.changed)
        controls = QGridLayout()
        controls.setVerticalSpacing(4)
        edit.addLayout(controls)
        self.writing_fields = {}
        defaults = Writing()
        for row, (key, title, low, high, suffix) in enumerate([
            ("size", "Размер букв", 50, 180, "%"),
            ("spacing", "Шаг строк", 36, 180, " px"),
            ("deviation", "Отклонение от сетки", 0, 22, " px"),
            ("roughness", "Корявость букв", 0, 100, "%"),
        ]):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low, high)
            slider.setAccessibleName(title)
            slider.setValue(int(self.settings.value(key, getattr(defaults, key))))
            field = QSpinBox()
            field.setAccessibleName(title)
            field.setRange(low, high)
            field.setSuffix(suffix)
            field.setValue(slider.value())
            field.setKeyboardTracking(False)
            field.setObjectName("writing")
            field.setFixedWidth(86)
            slider.valueChanged.connect(field.setValue)
            field.valueChanged.connect(slider.setValue)
            field.valueChanged.connect(self.changed)
            controls.addWidget(QLabel(title), row, 0)
            controls.addWidget(slider, row, 1)
            controls.addWidget(field, row, 2)
            self.writing_fields[key] = field
        controls.setColumnStretch(1, 1)
        presets = QHBoxLayout()
        edit.addLayout(presets)
        for cells, title in [(1, "В клетку"), (2, "Через одну")]:
            self.button(presets, title, lambda checked=False, n=cells: self.fit_grid(n))
        self.button(presets, "Сбросить", lambda: self.set_writing(Writing()))
        self.render_button = self.button(edit, "Переписать по-другому", self.reroll)
        self.render_button.setObjectName("primary")
        split.addWidget(left)

        right = QWidget()
        right.setObjectName("desk")
        preview = QVBoxLayout(right)
        preview.setContentsMargins(16, 24, 24, 20)
        header = QHBoxLayout()
        preview.addLayout(header)
        self.heading(header, "Предпросмотр")
        header.addStretch()
        self.save_button = self.button(header, "Сохранить PNG…", self.save)
        self.save_button.setObjectName("save")
        self.save_button.setEnabled(False)
        nav = QHBoxLayout()
        preview.addLayout(nav)
        self.prev = self.button(nav, "‹", lambda: self.turn(-1))
        self.counter = QLabel("Лист 1 из 1")
        self.counter.setMinimumWidth(110)
        nav.addWidget(self.counter)
        self.next = self.button(nav, "›", lambda: self.turn(1))
        nav.addStretch()
        self.zoom = QComboBox()
        self.zoom.addItems(["По ширине", "Весь лист", "75%", "100%", "150%"])
        self.zoom.currentIndexChanged.connect(self.display_page)
        nav.addWidget(self.zoom)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.sheet = QLabel("Здесь появится страница")
        self.sheet.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.sheet)
        preview.addWidget(self.scroll)
        split.addWidget(right)
        split.setSizes([440, 700])
        split.setChildrenCollapsible(False)
        split.splitterMoved.connect(self.display_page)
        self.statusBar().showMessage("Готово к вводу")
        self.editor.textChanged.connect(self.changed)
        self.fonts.currentIndexChanged.connect(self.changed)
        self.shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self.shortcut.activated.connect(self.reroll)
        self.changed()
        self.editor.setFocus()

    def heading(self, layout, title):
        label = QLabel(title)
        label.setObjectName("heading")
        layout.addWidget(label)

    def button(self, layout, name, action):
        button = QPushButton(name)
        button.clicked.connect(action)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(button)
        self.busy_controls.append(button)
        return button

    def insert(self, text, block=False):
        prefix = "\n" if block and self.editor.textCursor().positionInBlock() else ""
        self.editor.insertPlainText(prefix + text)
        self.editor.setFocus()

    def insert_table(self):
        cols, ok = QInputDialog.getInt(self, "Таблица", "Столбцов", 2, 1, 6)
        if not ok:
            return
        rows, ok = QInputDialog.getInt(self, "Таблица", "Строк вместе с заголовком", 3, 1, 40)
        if ok:
            header = "| " + " | ".join(f"Поле {i + 1}" for i in range(cols)) + " |\n"
            self.insert(header + ("|   " * cols + "|\n") * (rows - 1), block=True)

    def insert_formula(self):
        expression, ok = QInputDialog.getText(self, "Формула", "Выражение LaTeX", text=r"x = \frac{a}{b}")
        if ok and expression.strip():
            self.insert(f"$$ {expression.strip()} $$\n", block=True)

    def set_writing(self, style):
        for key, field in self.writing_fields.items():
            field.setValue(getattr(style, key))

    def fit_grid(self, cells):
        self.background.setCurrentText("Клетка")
        self.writing_fields["size"].setValue(75 if cells == 1 else 100)
        self.writing_fields["spacing"].setValue(cells * CELL_STEP)
        self.writing_fields["deviation"].setValue(0)

    def changed(self):
        for key, field in self.writing_fields.items():
            self.settings.setValue(key, field.value())
        self.settings.setValue("draft", self.editor.toPlainText())
        self.settings.setValue("selected", self.fonts.currentData())
        self.dimensions.setVisible(self.formats.currentIndex() == 3)
        self.settings.setValue("Лист", self.formats.currentText())
        self.settings.setValue("Фон", self.background.currentText())
        for field in self.inputs:
            self.settings.setValue(field.accessibleName(), field.value())
        self.revision += 1
        self.save_button.setEnabled(False)
        self.timer.start()
        self.statusBar().showMessage("Обновляю лист…")

    def reroll(self):
        self.seed = random.getrandbits(64)
        self.changed()

    def choose_font(self):
        path, _ = QFileDialog.getOpenFileName(self, "Добавить шрифт", "", "Шрифты (*.ttf *.otf *.TTF *.OTF)")
        if path:
            try:
                ImageFont.truetype(path, 50)
            except OSError as exc:
                self.failed(str(exc))
                return
            idx = self.fonts.findData(path)
            if idx < 0:
                self.fonts.addItem(Path(path).stem, path)
                idx = self.fonts.count() - 1
                self.settings.setValue("fonts", [self.fonts.itemData(i) for i in range(1, self.fonts.count())
                                                  if not self.fonts.itemData(i).startswith("@")])
            self.fonts.setCurrentIndex(idx)

    def import_photos(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Выберите листы с зелёными рамками", "",
                                                "Изображения (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not paths:
            return
        if len(paths) > 3:
            self.failed("Для одного почерка выберите до трёх листов.")
            return
        labels = ["Строчные буквы", "Заглавные буквы", "Цифры и знаки"]
        sheets = {}
        for path in paths:
            match = re.fullmatch(r"filled[_ -]?([123])", Path(path).stem, re.I)
            if match:
                index = int(match[1]) - 1
            else:
                label, ok = QInputDialog.getItem(self, "Тип листа", Path(path).name, labels, 0, False)
                if not ok:
                    return
                index = labels.index(label)
            if index in sheets:
                self.failed("Выбраны два листа одного типа.")
                return
            sheets[index] = path
        name, ok = QInputDialog.getText(self, "Новый почерк", "Название", text="Мой почерк")
        if ok and name.strip():
            self.start("Извлекаю образцы…", lambda: import_sheets(sheets, self.profile_dir, name.strip()),
                       self.photos_added)

    def photos_added(self, result):
        path, count = result
        with Image.open(path) as atlas:
            self.fonts.addItem(atlas.info["profile"], "@photo:" + str(path))
        self.fonts.setCurrentIndex(self.fonts.count() - 1)
        self.statusBar().showMessage(f"Почерк добавлен. Образцов: {count}")

    def open_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Распознать фото", "", "Изображения (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if path:
            try:
                with Image.open(path) as image:
                    self.ocr(ImageOps.exif_transpose(image).copy())
            except OSError as exc:
                self.failed(str(exc))

    def start(self, status, work, success):
        if self.job:
            return
        self.editor.setReadOnly(True)
        for button in self.busy_controls:
            button.setEnabled(False)
        self.fonts.setEnabled(False)
        self.statusBar().showMessage(status)
        self.job = Job(work)
        self.job.done.connect(success)
        self.job.error.connect(self.failed)
        self.job.finished.connect(self.finished)
        self.job.start()

    def finished(self):
        self.job.deleteLater()
        self.job = None
        self.editor.setReadOnly(False)
        self.fonts.setEnabled(True)
        for button in self.busy_controls:
            button.setEnabled(True)
        self.display_page()

    def failed(self, message):
        self.statusBar().showMessage("Не удалось выполнить операцию")
        QMessageBox.warning(self, "Рукопися", message)

    def ocr(self, photo):
        def work():
            from recognition import recognize
            return recognize(photo)
        self.start("Распознаю строки…", work, self.recognized)

    def recognized(self, text):
        self.editor.insertPlainText(text)
        self.statusBar().showMessage("Текст вставлен. Можно исправить его перед отрисовкой.")

    def render(self):
        if self.preview_job:
            return
        revision = self.revision
        text = self.editor.toPlainText()
        path = self.fonts.currentData()
        custom = tuple(field.value() for field in self.inputs)
        size = [(1654, 2339), (1165, 1654), (2339, 1654), custom, (1654, 0)][self.formats.currentIndex()]
        background = self.background.currentText()
        style = Writing(**{key: field.value() for key, field in self.writing_fields.items()})
        seed = self.seed

        def work():
            random.seed(seed)
            bank = {}
            font = None
            if path == "@bundled" or path.startswith("@photo:"):
                profile = ROOT / "sample-handwriting.png" if path == "@bundled" else Path(path[7:])
                bank = load_bank(profile)
            elif path == "@samples":
                if not self.samples:
                    self.samples = extract_from_green_boxes(str(ROOT / "filled_1.jpg"), SAMPLE_CHARS)
                bank = self.samples
            elif path:
                font = ImageFont.truetype(path, 50)
            return render_pages(text, bank, font, size, background, style)

        self.preview_revision = revision
        self.preview_job = Job(work)
        self.preview_job.done.connect(self.rendered)
        self.preview_job.error.connect(self.preview_failed)
        self.preview_job.finished.connect(self.preview_finished)
        self.preview_job.start()

    def preview_finished(self):
        self.preview_job.deleteLater()
        self.preview_job = None
        if self.preview_revision != self.revision and not self.timer.isActive():
            self.render()

    def preview_failed(self, message):
        if self.preview_revision == self.revision:
            self.statusBar().showMessage("Проверьте ввод. " + message.strip().splitlines()[-1][:95])

    def rendered(self, pages):
        if self.preview_revision != self.revision:
            return
        self.pages = pages
        self.valid_revision = self.revision
        self.index = min(self.index, len(pages) - 1)
        self.display_page()
        width, height = pages[0].size
        self.statusBar().showMessage(f"{width} × {height} px   ·   {len(self.editor.toPlainText())} симв.")

    def turn(self, step):
        self.index = max(0, min(len(self.pages) - 1, self.index + step))
        self.scroll.verticalScrollBar().setValue(0)
        self.display_page()

    def display_page(self):
        if not self.pages:
            self.save_button.setEnabled(False)
            return
        self.save_button.setEnabled(self.valid_revision == self.revision and not self.job)
        self.prev.setEnabled(self.index > 0)
        self.next.setEnabled(self.index + 1 < len(self.pages))
        self.counter.setText(f"Лист {self.index + 1} из {len(self.pages)}")
        page = self.pages[self.index]
        viewport = self.scroll.viewport()
        scale = max(100, viewport.width() - 32) / page.width
        if self.zoom.currentIndex() == 1:
            scale = min(scale, max(100, viewport.height() - 22) / page.height)
        elif self.zoom.currentIndex() >= 2:
            scale = int(self.zoom.currentText()[:-1]) / 100
        preview = page.resize((max(1, round(page.width * scale)), max(1, round(page.height * scale))),
                              Image.Resampling.BILINEAR)
        self.sheet.setPixmap(QPixmap.fromImage(ImageQt(preview)))
        self.sheet.adjustSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "scroll"):
            self.display_page()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить страницу", "Рукопися.png", "PNG (*.png)")
        if path and self.pages:
            try:
                target = Path(path).with_suffix(".png")
                outputs = [target] if len(self.pages) == 1 else [
                    target.with_name(f"{target.stem}-{i+1:02}.png") for i in range(len(self.pages))]
                if len(outputs) > 1 and any(item.exists() for item in outputs):
                    if QMessageBox.question(self, "Сохранить", "Заменить существующие страницы?") != QMessageBox.Yes:
                        return
                for page, output in zip(self.pages, outputs):
                    page.save(output, format="PNG", dpi=(200, 200))
                self.statusBar().showMessage(f"Сохранено листов: {len(outputs)} · {outputs[0]}")
            except OSError as exc:
                self.failed(str(exc))

    def closeEvent(self, event):
        if self.job or self.preview_job:
            event.ignore()
            self.statusBar().showMessage("Дождитесь завершения текущей операции.")
        else:
            super().closeEvent(event)


STYLE = """
    QWidget { font-size: 14px; color: #24372f; background: #fafbf8; }
    #desk, #desk QLabel, QScrollArea, QScrollArea > QWidget > QWidget { background: #e1e9e4; border: none; }
    QLabel#heading { font-size: 23px; font-weight: 700; }
    QPushButton, QComboBox, QSpinBox { padding: 8px 10px; border: 1px solid #cad6ce; background: white; border-radius: 7px; }
    QSpinBox#writing { padding: 3px 4px; }
    QSlider::groove:horizontal { height: 5px; border-radius: 2px; background: #d6e3dc; }
    QSlider::sub-page:horizontal { background: #398368; border-radius: 2px; }
    QSlider::handle:horizontal { width: 14px; margin: -5px 0; border-radius: 7px; background: #176249; }
    QPushButton:hover, QComboBox:hover { border-color: #367a61; background: #edf7f1; }
    QPushButton:pressed { background: #c6e1d4; }
    QPushButton:disabled { color: #95a19a; background: #edf0ee; }
    QPlainTextEdit { background: white; padding: 12px; font-size: 16px; border: 1px solid #cad6ce; border-radius: 9px; selection-background-color: #27735c; }
    QPlainTextEdit:focus { border-color: #44876d; }
    QPushButton#primary { color: #145440; background: #e2f2ea; padding: 11px; }
    QPushButton#primary:hover { background: #cee8db; }
    QPushButton#save:enabled { background: #176249; color: white; padding: 9px 17px; border: none; }
    QPushButton#save:hover { background: #24795d; }
    QStatusBar { color: #52695c; padding-left: 14px; }
    QSplitter::handle { background: #d4dfd8; }
    QToolTip { color: #20382d; background: white; }
"""


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window()
    window.show()
    sys.exit(app.exec())
