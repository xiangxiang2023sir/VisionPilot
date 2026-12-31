"""Optional local evidence replay. No desktop, model or network is accessed."""
import argparse
import io
from zipfile import ZipFile

from core import Halt, PatchChanged
from test_hover import POINT, PlayerReplay, scene


def replay(initial, first, second):
    # Verify that the historical 9% check rejects the actual first hover image.
    source=scene(initial)
    try:
        source.check_patch(scene(first),POINT,source.stamp)
    except PatchChanged as change:
        print(f'旧检查拦截 · 变化 {change.ratio:.2%}')
    else:
        raise ValueError('样本没有触发原检查')
    player=PlayerReplay()
    msg=player.run(initial,first,second)
    player.w.click.assert_called_once()
    print(msg,'· 模拟点击 1 次')


def main():
    parser=argparse.ArgumentParser(description='离线回放 60×36 的播放按钮悬停对照图')
    parser.add_argument('archive',help='含 hover9 三张 PNG 的原始 ZIP，仅读取这三个文件')
    args=parser.parse_args()
    try:
        from PIL import Image
    except ImportError:
        parser.error('此可选测试需 Pillow。操作台和普通单元测试不需要。')
    frames=[]
    with ZipFile(args.archive) as archive:
        for name in ('初始','悬停一','悬停二'):
            info=archive.getinfo('hover9-'+name+'.png')
            if info.file_size>1024*1024:
                parser.error('样本文件过大')
            with Image.open(io.BytesIO(archive.read(info)),formats=['PNG']) as image:
                if image.size!=(60,36):
                    parser.error('图像尺寸应为 60×36')
                frames.append(image.convert('RGB').tobytes())
    try:
        replay(*frames)
    except Halt as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
