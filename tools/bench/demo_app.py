"""A small window with a menu bar, for the menu task: Tools > Export > As Text writes a marker file."""
import sys
from PySide6.QtWidgets import QApplication, QMainWindow, QTextEdit
app = QApplication(sys.argv)
w = QMainWindow(); w.setWindowTitle("Notes Demo"); w.setCentralWidget(QTextEdit("Some notes.")); w.resize(700, 450)
def mark(what):
    open(sys.argv[1], "w").write(what)
    w.statusBar().showMessage(f"Done: {what}")
bar = w.menuBar()
f = bar.addMenu("File"); f.addAction("New", lambda: mark("new")); f.addAction("Print", lambda: mark("print"))
t = bar.addMenu("Tools"); t.addAction("Word Count", lambda: mark("count"))
e = t.addMenu("Export"); e.addAction("As PDF", lambda: mark("pdf")); e.addAction("As Text", lambda: mark("text"))
h = bar.addMenu("Help"); h.addAction("About", lambda: mark("about"))
w.show(); sys.exit(app.exec())
