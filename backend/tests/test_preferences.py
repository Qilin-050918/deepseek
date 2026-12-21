import httpx
import pytest
from test_runs import ORIGIN, case, login

pytestmark = pytest.mark.asyncio
PATH = '/api/preferences'


async def test_t24_01(case,credentials):
    client,url,_,app,user = case
    saved = dict(theme='dark',accent='teal',font_size=18,width=920,layout='document',code_theme='light',
                 shortcut='enter',auto_scroll=False,trace_open=True,default_model='local',effort='auto')
    assert (await client.patch(PATH,json=saved)).json()==saved
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=ORIGIN,headers={'Origin':ORIGIN}) as other:
        other.headers['X-CSRF-Token']=(await other.get('/api/auth/csrf')).json()['csrf_token']
        assert (await other.post('/api/auth/login',json=credentials)).status_code==200
        assert (await other.get(PATH)).json()==saved
        assert (await other.patch(PATH,json={'theme':'light'})).status_code==403
    assert (await client.patch(PATH,json={'font_size':16})).json()==dict(saved,font_size=16)
    for change in [{'user_id':user},{'width':80000},{'default_model':'missing'},{'effort':'high'},{'theme':'url(x)'}]:
        assert (await client.patch(PATH,json=change)).status_code==422
    await login(client,dict(credentials, username='乙'+credentials['username']))
    assert (await client.get(PATH)).json()['default_model']==''
    assert (await client.get(PATH,headers={'X-Workspace-User':user})).status_code != 200


async def test_chat_effort(case):
    client, url=case[:2]
    change=url[:-5]+'/update'
    assert (await client.post(change,json={'model_alias':'local','effort':'auto'})).status_code==200
    assert (await client.get(url[:-5]+'/history')).json()['effort']=='auto'
    assert (await client.post(change,json={'model_alias':'local','effort':'high'})).status_code==422
    await client.post(change,json={'model_alias':''})
    assert (await client.get(url[:-5]+'/history')).json()['effort'] is None
