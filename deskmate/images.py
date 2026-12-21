"""올린 사진을 아이콘으로 (PLAN.md ④). 파일은 data/icons/ 에만 둔다."""
import io

from PIL import Image, ImageDraw, ImageOps

MAX_FILE = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIZE = 32
_FORMATS = ("PNG", "JPEG")
# 상태 점의 색
DOTS = {"rec": "#7a828b", "pause": "#a39c95", "study": "#8fb8aa"}
# 기본 도트 아이콘: 체크 표시가 있는 종이
_DOTS = ("................",
         "..##########....",
         "..#oooooooo##...",
         "..#ooooooooo#...",
         "..#oooooooxo#...",
         "..#ooooooxxo#...",
         "..#oxoooxxoo#...",
         "..#oxxoxxooo#...",
         "..#ooxxxoooo#...",
         "..#oooxooooo#...",
         "..#ooooooooo#...",
         "..#o------oo#...",
         "..#ooooooooo#...",
         "..###########...",
         "................",
         "................")
_COLORS = {".": (0, 0, 0, 0), "#": (58, 53, 50, 255), "o": (252, 253, 252, 255),
           "x": (143, 184, 170, 255), "-": (122, 130, 139, 255)}


def square(data: bytes) -> Image.Image:
    """가운데를 정사각형으로 자른 그림. png, jpg 가 아니거나 너무 크면 ValueError."""
    if len(data) > MAX_FILE:
        raise ValueError("too big")
    try:
        image = Image.open(io.BytesIO(data), formats=_FORMATS)
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("too many pixels")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("not a picture") from e
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    cropped = image.crop((left, top, left + side, top + side))
    cropped.info.clear()  # 부가 정보(EXIF 등)는 남기지 않는다
    return cropped


def default_png() -> bytes:
    image = Image.new("RGBA", (16, 16))
    image.putdata([_COLORS[dot] for line in _DOTS for dot in line])
    out = io.BytesIO()
    image.resize((SIZE, SIZE), Image.NEAREST).save(out, "PNG")
    return out.getvalue()


def todo_path(folder, key):
    """key 는 todos.KEY 로 확인한 것만 넣는다."""
    return folder / f"todo-{key.replace(':', '-')}.png"


def save_todo(folder, key, data, original: bool):
    image = square(data)
    if not original:
        image = image.resize((SIZE, SIZE), Image.LANCZOS)
    folder.mkdir(parents=True, exist_ok=True)
    image.save(todo_path(folder, key), "PNG")


def remove_todo(folder, key):
    todo_path(folder, key).unlink(missing_ok=True)


def remove_all_todos(folder):
    for path in folder.glob("todo-*.png"):
        path.unlink(missing_ok=True)


def app_path(folder, state):
    return folder / f"app_{state}.ico"


def save_app(folder, data):
    """상태마다 16, 32px .ico. 오른쪽 아래 점이 상태를 보인다."""
    photo = square(data)
    folder.mkdir(parents=True, exist_ok=True)
    for state, color in DOTS.items():
        sizes = []
        for size in (32, 16):
            image = photo.resize((size, size), Image.LANCZOS)
            start = size * 10 // 16
            ImageDraw.Draw(image).ellipse((start, start, size - 1, size - 1), fill=color)
            sizes.append(image)
        sizes[0].save(app_path(folder, state), "ICO", sizes=[(16, 16), (32, 32)],
                      append_images=sizes[1:])


MINI_SIZE = 56


def mini_path(folder, state):
    return folder / f"mini_{state}.png"


def save_mini(folder, data):
    """미니 아이콘: 56px png. 투명한 부분을 지키고, 상태마다 오른쪽 아래에 점을 그린다."""
    photo = square(data)
    # 곱한 알파로 줄여야 투명한 가장자리에 색이 번지지 않는다.
    small = photo.convert("RGBa").resize((MINI_SIZE, MINI_SIZE), Image.LANCZOS).convert("RGBA")
    folder.mkdir(parents=True, exist_ok=True)
    start = MINI_SIZE * 10 // 16
    for state, color in DOTS.items():
        image = small.copy()
        ImageDraw.Draw(image).ellipse((start, start, MINI_SIZE - 1, MINI_SIZE - 1), fill=color)
        image.save(mini_path(folder, state), "PNG")


def remove_mini(folder):
    for state in DOTS:
        mini_path(folder, state).unlink(missing_ok=True)


def remove_app(folder):
    for state in DOTS:
        app_path(folder, state).unlink(missing_ok=True)
