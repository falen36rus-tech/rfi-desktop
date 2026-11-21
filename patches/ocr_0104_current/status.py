_update_state_before_draft_visibility = MainWindow._update_state


def _update_state_without_draft_badge(self):
    _update_state_before_draft_visibility(self)
    self.state_label.setVisible(self.state_label.text() != 'Черновик · реквизиты не сверены')


MainWindow._update_state = _update_state_without_draft_badge
