from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QLabel, QHBoxLayout


_init_before_branding = MainWindow.__init__


def _init_with_branding(self, *args, **kwargs):
    _init_before_branding(self, *args, **kwargs)
    root = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd() / 'release_010321/RFI_Desktop'
    logo = QPixmap(str(root / 'assets' / 'cc7_logo.png'))
    if logo.isNull():
        return
    title = self.findChild(QLabel, 'title')
    if title is not None:
        for heading in self.findChildren(QHBoxLayout):
            position = heading.indexOf(title)
            if position >= 0:
                badge = QLabel(title.parentWidget())
                badge.setObjectName('cc7_logo')
                badge.setAccessibleName('Логотип CC‑7')
                badge.setPixmap(logo.scaled(94, 52, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
                heading.insertWidget(position, badge)
                break
    icon = QIcon(logo)
    self.setWindowIcon(icon)
    # Apply after the startup routine sets its default icon.
    QTimer.singleShot(0, self, lambda: self.setWindowIcon(icon))


MainWindow.__init__ = _init_with_branding
