"""Compare rendered pages without a project store."""

from io import BytesIO

from PIL import Image, ImageChops, ImageFilter


def _small(raw):
    with Image.open(BytesIO(raw)) as im:
        ratio = im.width / im.height
        return im.convert("RGB").resize((224, 126), Image.Resampling.LANCZOS), ratio


def _ink(im):
    color = max(im.getcolors(maxcolors=im.width * im.height))[1]
    dist = ImageChops.difference(im, Image.new("RGB", im.size, color))
    return _max_channel(dist).point(lambda v: min(255, v * 4))


def _max_channel(rgb):
    r, g, b = rgb.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _sum(im):
    return sum(i * n for i, n in enumerate(im.histogram()))


def similarity(a, b):
    """Foreground-weighted colour, edge overlap and aspect ratio. No empty-content bonus."""
    return compare_features(features(a), features(b))


def features(raw):
    """Prepare once for a bounded series of comparisons. Keep no global image cache."""
    image, ratio = _small(raw)
    edges = (
        image.convert("L")
        .filter(ImageFilter.FIND_EDGES)
        .crop((1, 1, image.width - 1, image.height - 1))
    )
    return image, ratio, _ink(image), edges


def compare_features(a, b):
    left, ra, ink_a, ea = a
    right, rb, ink_b, eb = b
    union = ImageChops.lighter(ink_a, ink_b)
    delta = _max_channel(ImageChops.difference(left, right))
    foreground = ImageChops.multiply(delta, union)
    color = 1 - _sum(foreground) / (255 * max(1, _sum(union) / 255))

    mag = _sum(ea) + _sum(eb)
    common = 2 * _sum(ImageChops.darker(ea, eb)) / mag if mag else color
    backdrop = 1 - _sum(delta) / (255 * left.width * left.height)
    # If both pages are solid, the canvas colour is the only discriminating information.
    if not _sum(union):
        common = color = backdrop
    result = (0.5 * color + 0.35 * common + 0.15 * backdrop) * min(ra, rb) / max(ra, rb)
    return {
        "score": round(100 * result, 2),
        "ink": round(100 * color, 1),
        "edge": round(100 * common, 1),
        "canvas": round(100 * backdrop, 1),
        "ratio": round(100 * min(ra, rb) / max(ra, rb), 1),
    }
