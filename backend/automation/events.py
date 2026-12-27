"""Only emit task labels from the pinned local checks. Never serialize result data."""
import json
import os
import time
from ansible.plugins.callback import CallbackBase


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = 'aggregate'
    CALLBACK_NAME = 'portal_events'
    CALLBACK_NEEDS_ENABLED = True

    def v2_playbook_on_task_start(self, task, is_conditional):
        self.start = time.monotonic()

    def record(self, result, status):
        task = result._task
        if task.no_log or result._result.get('_ansible_no_log'):
            return
        event = dict(name=task.get_name()[:125], status=status, at=int(time.time()),
                     ms=round((time.monotonic()-self.start)*1000))
        if task.get_name()=='Check that the stage resolves to upstream operations':
            self.stage=getattr(self,'stage',int(os.environ.get('PORTAL_CHECKPOINT',0))-1)+1
        if hasattr(self,'stage'):
            event['stage']=self.stage
        with open(os.path.join(os.environ['HOME'],'events.jsonl'),'a') as stream:
            stream.write(json.dumps(event)+'\n')

    def v2_runner_item_on_ok(self, result):
        if result._task.no_log or result._result.get('_ansible_no_log'):
            return
        item=result._result.get('item',{})
        if isinstance(item,dict) and 'identifier' in item:
            with open(os.path.join(os.environ['HOME'],'events.jsonl'),'a') as stream:
                stream.write(json.dumps(dict(name='目录检查',node=item['identifier'],
                                             status='ok',at=int(time.time())))+'\n')

    def v2_runner_on_ok(self, result):
        self.record(result,'changed' if result.is_changed() else 'ok')

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self.record(result,'failed')

    def v2_runner_on_skipped(self, result):
        self.record(result,'skipped')
