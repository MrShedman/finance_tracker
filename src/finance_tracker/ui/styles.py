APP_STYLE = """
QWidget {
    color: #E8EFF7;
    font-family: Inter, "SF Pro Text", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget { background: #09131E; }
QLabel { background: transparent; }
QFrame[role="card"] {
    background: #111C2A;
    border: 1px solid #22364A;
    border-radius: 13px;
}
QFrame[role="summary"] {
    background: #142435;
    border: 1px solid #263B50;
    border-radius: 10px;
}
QFrame[role="toolbar"] {
    background: #101D2A;
    border: 1px solid #213448;
    border-radius: 10px;
}
QFrame[role="controlBar"] {
    background: #0D1925;
    border: 1px solid #22374A;
    border-radius: 9px;
}
QFrame[role="sticky"] {
    background: #101F2D;
    border: 1px solid #315069;
    border-radius: 10px;
}
QLabel[role="title"] { font-size: 27px; font-weight: 700; color: #F5F9FD; }
QLabel[role="cardTitle"] { font-size: 17px; font-weight: 650; color: #F3F7FB; }
QLabel[role="muted"] { color: #8EA1B5; font-size: 12px; }
QLabel[role="editorStatus"] { color: #8EA1B5; font-size: 11px; font-weight: 600; }
QLabel[role="editorStatus"][state="dirty"] { color: #FFB86B; }
QLabel[role="editorStatus"][state="saved"] { color: #5DE3A1; }
QLabel[role="editorStatus"][state="editing"] { color: #77C9FF; }
QLabel[role="badge"] {
    color: #AFC0CF;
    background: #172838;
    border: 1px solid #2B4256;
    border-radius: 9px;
    padding: 3px 8px;
    font-size: 10px;
    font-weight: 700;
}
QLabel[role="badge"][state="live"] { color: #5DE3A1; border-color: #2E725C; }
QLabel[role="badge"][state="cached"] { color: #FFCF79; border-color: #765F32; }
QLabel[role="badge"][state="manual"] { color: #AFC0CF; }
QLabel[role="fieldLabel"] { color: #AABAC9; font-size: 10px; font-weight: 700; }
QLabel[role="summaryTitle"] { color: #8298AC; font-size: 9px; font-weight: 750; }
QLabel[role="summaryValue"] { color: #F5FAFF; font-size: 19px; font-weight: 700; }
QLabel[role="stickyLabel"] { color: #8298AC; font-size: 9px; font-weight: 700; }
QLabel[role="stickyValue"] { color: #F5FAFF; font-size: 15px; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
    background: #0C1723;
    border: 1px solid #2A4055;
    border-radius: 7px;
    min-height: 31px;
    padding: 0 8px;
    selection-background-color: #247F7B;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover {
    border-color: #3A5870;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
    border: 1px solid #38D6C7;
}
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 22px; }
QComboBoxPrivateContainer {
    background: #0C1723;
    border: 1px solid #2A4055;
}
QComboBox QAbstractItemView {
    background: #0C1723;
    color: #E8EFF7;
    border: 1px solid #2A4055;
    outline: none;
    selection-background-color: #214B54;
    selection-color: #F4FBFC;
}
QComboBox QAbstractItemView::item {
    background: #0C1723;
    color: #E8EFF7;
    min-height: 27px;
    padding: 3px 8px;
}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {
    background: #214B54;
    color: #F4FBFC;
}
QPushButton {
    background: #1A2A3A;
    border: 1px solid #30475C;
    border-radius: 7px;
    min-height: 31px;
    padding: 0 12px;
    font-weight: 600;
}
QPushButton:hover { background: #22374A; }
QPushButton:pressed { background: #172535; }
QPushButton:disabled { color: #65798B; background: #142230; border-color: #233647; }
QPushButton[role="primary"] { background: #28B8AB; border-color: #28B8AB; color: #071412; }
QPushButton[role="primary"]:hover { background: #3DCEC0; }
QPushButton[role="danger"] { color: #FF9398; background: transparent; border-color: transparent; }
QPushButton[role="danger"]:hover { background: #34212A; border-color: #61333E; }
QPushButton[role="danger"]:disabled { color: #465A6B; background: transparent; border-color: transparent; }
QPushButton[role="nav"] { background: transparent; border-color: transparent; color: #95A9BA; }
QPushButton[role="nav"]:hover { color: #E8EFF7; background: #172838; }
QPushButton[role="nav"][active="true"] { color: #50DACD; background: #173037; }
QPushButton[role="mode"] { min-height: 27px; padding: 0 10px; }
QPushButton[role="mode"][active="true"] { color: #071412; background: #5AD9CD; border-color: #5AD9CD; }
QTableWidget {
    background: #0D1825;
    alternate-background-color: #101E2C;
    border: 1px solid #22374A;
    border-radius: 8px;
    selection-background-color: #214B54;
    selection-color: #F4FBFC;
}
QTableWidget::item { padding: 4px 7px; border-bottom: 1px solid #172A3A; }
QHeaderView::section {
    background: #172636;
    color: #96A9BA;
    border: none;
    border-bottom: 1px solid #2A3E51;
    padding: 7px 6px;
    font-size: 10px;
    font-weight: 700;
}
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: #22374A; border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2C4054; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #EAF5F4; color: #10202A; border: none; padding: 7px; }
QStatusBar { color: #7890A5; background: #09131E; }
"""
