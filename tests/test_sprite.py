import unittest

from brokkr.gui import sprite


class SpriteTests(unittest.TestCase):
    def test_every_frame_is_well_formed(self):
        for state in sprite.ANIMS:
            for grid in sprite.frames(state):
                self.assertEqual(len(grid), sprite.H, state)
                for row in grid:
                    self.assertEqual(len(row), sprite.W, state)
                    unknown = set(row) - set(sprite.PALETTE) - {"."}
                    self.assertFalse(unknown, f"{state}: unknown palette chars {unknown}")

    def test_body_is_symmetric(self):
        for row in sprite.BODY[:32]:
            self.assertEqual("".join(row), "".join(row)[::-1])

    def test_cairo_buffer(self):
        data, stride = sprite.to_cairo_argb(sprite.frames("idle")[0])
        self.assertEqual(stride, sprite.W * 4)
        self.assertEqual(len(data), sprite.W * sprite.H * 4)
        self.assertNotEqual(sprite.to_rgba(sprite.frames("walk")[0]),
                            sprite.to_rgba(sprite.frames("walk")[0], flip=True))
