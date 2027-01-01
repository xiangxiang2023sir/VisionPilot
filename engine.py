"""One bounded, page-aware interpreter for every validated Plan."""
from dataclasses import dataclass, replace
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
    page=plan.page
    proof=''
    def preflight(index):
        if plan.pages is None:
            port.preflight(plan)
            return
        end=next((i for i in range(index,len(plan.steps))
                  if plan.steps[i]['action']=='TRANSITION'),len(plan.steps))
        port.preflight(replace(plan,page=page,steps=plan.steps[index:end]))

    def done(status,msg,code=''):
        return Result(status,step['step'],step['action'],step.get('target',step.get('page','')),
                      port.sent, status in ('SUCCESS','ALREADY_DONE'),
                      round(1000*(now()-start)),code,msg)

    def guard():
        if now()>=limit:raise Blocked('E3003','流程超时')
        port.check(plan.app,page,limit)

    def read(target):
        guard()
        return port.read(plan.controls[target],limit)

    def check_text(condition):
        value=read(condition['target'])
        if value!=condition['equals']:
            raise Blocked('E2005','读数不符合执行前置条件，未发送该步骤的输入')
        return value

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
        baseline=None
        if plan.steps[0]['action']=='WAIT_PAGE':wait_page()
        else:guard()
        preflight(0)
        if plan.goal and read(plan.goal['target'])==plan.goal['equals']:
            guard()
            return done('ALREADY_DONE','目标已满足，未发送输入')
        for index,step in enumerate(plan.steps):
            op=step['action']
            if op=='TRANSITION':
                dest=plan.pages[step['page']]
                log(f"{step['step']} · 等待 {step['via']} → {dest['name']}")
                detail=port.transition(step['via'],dest,limit)
                page=dest
                guard()
                preflight(index+1)
                checked=True
                proof='已核实目标页面 · '+page['name']
                log(proof+' · '+detail)
                continue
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
            if op in ('PRESS','CLICK','HOVER','INPUT','HOTKEY','SUBMIT_TEXT'):
                checked=False
                if op=='INPUT' and read(target)!='':
                    raise Blocked('E2003','编辑区已有内容，未覆盖或追加')
                if index and plan.steps[index-1]['action']=='CHECK_TEXT':
                    baseline=check_text(plan.steps[index-1])
                next_step=plan.steps[index+1] if index+1<len(plan.steps) else None
                switching=next_step and next_step['action']=='TRANSITION'
                if switching:
                    port.expect(next_step['via'],plan.pages[next_step['page']])
                port.dispatch(step,plan.controls.get(target),limit)
                # During a declared handoff the old HWND can legitimately lose focus.
                # Only the read-only transition observer may run after that input.
                if not switching:port.wait(.12)
            elif op=='WAIT':
                port.wait(step['ms']/1000)
            elif op=='WAIT_PAGE':
                continue
            elif op=='SCREENSHOT':
                port.snapshot()
            elif op=='CHECK_TEXT':
                check_text(step)
            elif op in ('READ_TEXT','READ_SELECTION'):
                # Only retry observations. A delayed read must never replay input.
                until=min(limit,now()+3)
                while True:
                    guard()
                    if op=='READ_TEXT':
                        value=read(target)
                        if value==step['equals'] and (not step.get('changed') or value!=baseline):
                            break
                    elif port.all_selected(plan.controls[target]):
                        break
                    if now()>=until:raise Blocked('E3002','未读到预期结果')
                    port.wait(.15)
                checked=True
                proof='已回读并核实状态变化' if step.get('changed') else '已回读并核实目标值'
            else:
                raise Blocked('E4002','不支持的动作')
        guard()
        if checked:return done('SUCCESS',proof)
        if port.sent:return done('PENDING','输入已发出，缺少结果验证，不要重复操作','E3002')
        return done('READY','检查完成，未发送输入')
    except Exception as exc:
        reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__
        code=getattr(exc,'code','E3001')
        if port.sent:
            return done('PENDING','已发送或可能部分发送，勿重试 · '+reason,code)
        if port.stopped():state='STOPPED'
        elif code=='E3003':state='TIMEOUT'
        elif code in ('E2001','E2002','E2003','E2004'):state='NEED_LEARNING'
        else:state='FAILED'
        return done(state,reason,code)
    finally:
        port.close()
