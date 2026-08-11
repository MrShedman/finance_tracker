APP_STYLE = """
QWidget {
    background: transparent;
    color: #E8EFF7;
    font-family: Inter, "SF Pro Text", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget { background: #0B1420; }
QLabel { background: transparent; }
QFrame[role="card"] {
    background: #111C2A;
    border: 1px solid #203247;
    border-radius: 12px;
}
QFrame[role="summary"] {
    background: #152536;
    border: 1px solid #263B50;
    border-radius: 9px;
}
QLabel[role="title"] { font-size: 25px; font-weight: 700; color: #F5F9FD; }
QLabel[role="cardTitle"] { font-size: 16px; font-weight: 650; color: #F3F7FB; }
QLabel[role="muted"] { color: #8EA1B5; font-size: 12px; }
QLabel[role="fieldLabel"] { color: #A7B7C8; font-size: 11px; font-weight: 600; }
QLabel[role="summaryTitle"] { color: #8298AC; font-size: 9px; font-weight: 700; }
QLabel[role="summaryValue"] { color: #F5FAFF; font-size: 18px; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {
    background: #0C1723;
    border: 1px solid #2A4055;
    border-radius: 6px;
    min-height: 30px;
    padding: 0 8px;
    selection-background-color: #247F7B;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
    border: 1px solid #38D6C7;
}
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 22px; }
QPushButton {
    background: #1A2A3A;
    border: 1px solid #30475C;
    border-radius: 6px;
    min-height: 30px;
    padding: 0 12px;
    font-weight: 600;
}
QPushButton:hover { background: #22374A; }
QPushButton[role="primary"] { background: #28B8AB; border-color: #28B8AB; color: #071412; }
QPushButton[role="primary"]:hover { background: #3DCEC0; }
QPushButton[role="danger"] { color: #FF9398; }
QTableWidget {
    background: #0D1825;
    alternate-background-color: #101E2C;
    border: 1px solid #22374A;
    border-radius: 7px;
    gridline-color: #1C2E40;
    selection-background-color: #214B54;
    selection-color: #F4FBFC;
}
QHeaderView::section {
    background: #172636;
    color: #96A9BA;
    border: none;
    border-bottom: 1px solid #2A3E51;
    padding: 7px 6px;
    font-size: 10px;
    font-weight: 700;
}
QScrollBar:vertical { background: #0B1420; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2C4054; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #EAF5F4; color: #10202A; border: none; padding: 7px; }
QStatusBar { color: #7890A5; }
"""
