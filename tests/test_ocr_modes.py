"""Regression for state retained by RapidOCR between line and page calls."""
import io
from types import SimpleNamespace
from PIL import Image

from rfi_desktop.ocr import LocalOCREngine


class StatefulOCR:
    def __init__(self):
        self.flags = {'use_det':True, 'use_cls':True, 'use_rec':True}
    def __call__(self, pixels, **kwargs):
        self.flags.update(kwargs)
        return SimpleNamespace(txts=['Readable document text'], scores=[.99],
                               boxes=[[(1,1),(150,1),(150,15),(1,15)]] if self.flags['use_det'] else None)


def fixture_image():
    stream = io.BytesIO()
    Image.new('RGB',(200,60),'white').save(stream,format='PNG')
    return stream.getvalue()


def test_page_ocr_restores_detection_after_line_recognition():
    engine = LocalOCREngine()
    engine._verified = True
    engine._engine = StatefulOCR()
    for _ in range(3):
        assert engine.recognize_line(fixture_image()).words
        assert not engine._engine.flags['use_det']
        assert engine.recognize(fixture_image()).words
        assert engine._engine.flags['use_det']


def test_orientation_probe_restores_detection_after_line_recognition():
    engine = LocalOCREngine()
    engine._verified = True
    engine._engine = StatefulOCR()
    engine.recognize_line(fixture_image())
    engine.detect_rotation(fixture_image())
    assert engine._engine.flags['use_det']


def test_upside_down_page_gets_a_page_rotation_instead_of_line_only_flips():
    class OrientationOCR:
        def __call__(self,pixels,**kwargs):
            assert kwargs['use_cls'] is False
            if pixels[0,0].max() == 0:
                return SimpleNamespace(txts=['Readable orientation words ' * 15],scores=[.99],
                                       boxes=[[(1,1),(190,1),(190,15),(1,15)]])
            return SimpleNamespace(txts=None,boxes=None,scores=None)
    image = Image.new('RGB',(200,60),'white')
    image.putpixel((199,59),(0,0,0))
    stream = io.BytesIO(); image.save(stream,format='PNG')
    engine = LocalOCREngine()
    engine._verified = True
    engine._engine = OrientationOCR()
    assert engine.detect_rotation(stream.getvalue()) == 180
