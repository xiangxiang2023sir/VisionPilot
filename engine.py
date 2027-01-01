"""One bounded, single-window interpreter for every validated Plan."""
from dataclasses import dataclass
import time
from core import Halt


class Blocked(Halt):
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code


class Unavailable(Blocked):
    """Known inapplicable method, before any input or pointer movement."""


@dataclass(frozen=True)
class Result:
    status: str
    step: int | str
    action: str
    target: str
    executed: bool
    verified: bool
    duration_ms: int
    error_code: str
    message: str


def run(plan,port,log,now=time.monotonic):
    start=now()
    limit=start+45
    step={'step':0,'action':'CHECK_PAGE'}
    checked=False

    def done(status,msg,code=''):
        return Result(status,step['step'],step['action'],step.get('target',''),
                      port.sent, status in ('SUCCESS','ALREADY_DONE'),
                      round(1000*(now()-start)),code,msg)

    def guard():
        if now()>=limit:raise Blocked('E3003','流程超时')
        port.check(plan.app,plan.page,limit)

    def read(target):
        guard()
        return port.read(plan.controls[target],limit)

    def wait_page():
        until=min(limit,now()+3)
        while True:
            try:
                guard()
                return
            except Blocked as exc:
                if exc.code!='E2001':raise
                if now()>=until:raise Blocked('E3003','等待当前页面超时') from None
                port.wait(.15)

    try:
        if plan.steps[0]['action']=='WAIT_PAGE':wait_page()
        else:guard()
        port.preflight(plan)
        if plan.goal and read(plan.goal['target'])==plan.goal['equals']:
            guard()
            return done('ALREADY_DONE','目标已满足，未发送输入')
        for step in plan.steps:
            op=step['action']
            if op=='WAIT_PAGE':wait_page()
            else:guard()
            target=step.get('target','')
            log(f"{step['step']} · {op} {target}")
            if op=='CHOOSE':
                # Never include dispatch or verification in the fallback loop.
                for method in step['methods']:
                    guard()
                    try:
                        port.eligible(method,plan.controls.get(method.get('target')))
                    except Unavailable as exc:
                        log(f"跳过 {method['action']} · {exc}")
                        continue
                    step=dict(method,step=step['step'])
                    target=method.get('target','')
                    op=method['action']
                    log('选用 '+plan.method_name(method))
                    break
                else:
                    raise Blocked('E2002','没有满足条件的执行方法')
            if op in ('PRESS','CLICK','HOVER','INPUT','HOTKEY'):
                checked=False
                if op=='INPUT' and read(target)!='':
                    raise Blocked('E2003','编辑区已有内容，未覆盖或追加')
                port.dispatch(step,plan.controls.get(target),limit)
                port.wait(.12)
            elif op=='WAIT':
                port.wait(step['ms']/1000)
            elif op=='WAIT_PAGE':
                continue
            elif op=='SCREENSHOT':
                port.snapshot()
            elif op in ('READ_TEXT','READ_SELECTION'):
                # Only retry observations. A delayed read must never replay input.
                until=min(limit,now()+3)
                while True:
                    guard()
                    if op=='READ_TEXT':
                        if read(target)==step['equals']:break
                    elif port.all_selected(plan.controls[target]):
                        break
                    if now()>=until:raise Blocked('E3002','未读到预期结果')
                    port.wait(.15)
                checked=True
            else:
                raise Blocked('E4002','不支持的动作')
        guard()
        if checked:return done('SUCCESS','已回读并核实目标值')
        if port.sent:return done('PENDING','输入已发出，缺少结果验证，不要重复操作','E3002')
        return done('READY','检查完成，未发送输入')
    except Exception as exc:
        reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__
        code=getattr(exc,'code','E3001')
        if port.sent:
            return done('PENDING','已发送或可能部分发送，勿重试 · '+reason,code)
        if port.stopped():state='STOPPED'
        elif code=='E3003':state='TIMEOUT'
        elif code in ('E2001','E2002','E2003'):state='NEED_LEARNING'
        else:state='FAILED'
        return done(state,reason,code)
    finally:
        port.close()
