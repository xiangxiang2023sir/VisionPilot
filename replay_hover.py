"""Optional local evidence replay. No desktop, model or network is accessed."""
import argparse
import io
import time
from zipfile import ZipFile

from core import Frame, Halt, PatchChanged, require
from test_hover import POINT, RECT, PlayerReplay, scene
import playback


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


def replay_tips(read,staged=False):
    print('使用实测局部图，模拟窗口、鼠标落点和点击。')
    if staged:
        print('P1 仅模拟提前出现的同型提示框，缺失的稳定帧借用 P2。')
    else:
        print('缺少第二帧，假设悬停画面保持不变。')
    for case in ('R1','R2','R3','P1','P2','P3','外部遮挡'):
        player=PlayerReplay()
        blocked=case=='外部遮挡'
        if staged and case in ('P1','P3','R1'):
            initial,current,first=[read(f'{case}-{key}.png',strip=True)
                                   for key in ('before','stage-1','stage-2')]
        else:
            initial,current,first=[read(f'{case}-{key}.png')
                                   for key in ('source','before-move','hover')]
        direct=staged and case in ('R1','P3')
        last=first
        if staged and not direct and not blocked:
            last=read('P2-stable.png' if case=='P1' else f'{case}-stable.png')
        if staged and case=='P1':
            capture=player.d.capture
            def early_tip(**kwargs):
                frame=capture(**kwargs)
                if frame.fid=='F002':
                    player.show_tip()
                return frame
            player.d.capture=early_tip
        elif not direct:
            player.during_review(player.cover_button if blocked else player.show_tip)
        try:
            msg=player.run(initial,first,last,current=current)
        except Halt as exc:
            if not blocked or 'PID 9876' not in str(exc):
                raise
            player.w.click.assert_not_called()
            print(case,'· 已拦截模拟外部窗口 · 模拟点击 0 次')
        else:
            if blocked or (not direct and '旁侧提示框匹配' not in (msg or '')):
                raise ValueError(f'{case} 未按预期复核提示框或拦截遮挡')
            player.w.click.assert_called_once()
            print(case,msg or '原检查通过','· 模拟点击 1 次')


def replay_playback(read):
    """Exercise dispatch, the first preview and independent reads separately."""
    print('使用控制栏裁片回放点击与复读。窗口、输入和等待均为模拟，未测试点击前的两次间隔读数。')
    for case in ('R1','P1','R2','P2','R3','P3','外部遮挡'):
        def strip(key):
            rgb=read(f'{case}-{key}.png',full=True)
            data=bytearray(400*200*3)
            for y in range(160):
                start=((40+y)*400+32)*3
                data[start:start+900]=rgb[900*y:900*(y+1)]
            return Frame(key,RECT,bytes(data),time.monotonic())
        p=PlayerReplay()
        blocked=case=='外部遮挡'
        original=strip('stage-1' if blocked else 'before')
        anchor=playback.landmark(original,playback.point(96,166))[0]
        box,_=playback.locate(original,anchor)
        p.w.mouse_position=lambda:box[:2]
        p.during_review(p.cover_button if blocked else lambda:p.show_tip(point=box))
        p.w.grab.side_effect=[strip(f'stage-{i}').rgb for i in range(1,3 if blocked else 4)]
        try:
            p.d.perform(original,'player_click',box,'',time.monotonic()+5)
        except Halt as exc:
            if not blocked or 'PID 9876' not in str(exc):raise
            p.w.click.assert_not_called()
            print(case,'· 已拦截 · 零点击')
            continue
        require(not blocked,'外部窗口未拦截')
        p.w.click.assert_called_once()
        goal=playback.PLAY if case.startswith('R') else playback.PAUSE
        readings=[]
        for image in (original,strip('internal'),strip('after'),strip('later')):
            readings.append(playback.observe(image,anchor,lambda line:print(case,line)))
        require(playback.consistent(*readings[-2:],goal),'延时读数不支持目标状态')
        print(case,goal,'· 两次独立读数一致 · 模拟点击 1 次')


def main():
    parser=argparse.ArgumentParser(description='离线回放 60×36 的播放按钮悬停对照图')
    parser.add_argument('archive',help='含 hover9 或 R1～P3 和外部遮挡局部图的原始 ZIP')
    args=parser.parse_args()
    try:
        from PIL import Image
    except ImportError:
        parser.error('此可选测试需 Pillow。操作台和普通单元测试不需要。')
    with ZipFile(args.archive) as archive:
        def read(name,strip=False,full=False):
            info=archive.getinfo(name)
            if info.file_size>1024*1024:
                parser.error('样本文件过大')
            with Image.open(io.BytesIO(archive.read(info)),formats=['PNG']) as image:
                if strip or full:
                    if image.size!=(300,160):
                        parser.error('控制栏裁片应为 300×160')
                    # The paired stage and local recordings place the point at (64,126).
                    if strip:image=image.crop((34,108,94,144))
                elif image.size!=(60,36):
                    parser.error('图像尺寸应为 60×36')
                return image.convert('RGB').tobytes()
        try:
            if 'R1-internal.png' in archive.namelist():
                replay_playback(read)
            elif 'P1-stage-2.png' in archive.namelist():
                replay_tips(read,staged=True)
            elif 'R1-source.png' in archive.namelist():
                replay_tips(read)
            else:
                replay(*(read('hover9-'+name+'.png') for name in ('初始','悬停一','悬停二')))
        except (Halt,KeyError,ValueError) as exc:
            parser.error(str(exc))


if __name__=='__main__':
    main()
