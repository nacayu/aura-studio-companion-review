import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import bridge

class MCPIntegrationTest(unittest.TestCase):
    def test_mcp_protocol_routes_to_desktop_and_saves_work(self):
        async def run(folder):
            with patch.dict(os.environ,{'LOCALAPPDATA':folder}):
                server=bridge.Bridge(lambda request:{'confirmed':True,'action':request['action']})
                try:
                    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).resolve().parent.parent/'mcp_server.py')],env={**os.environ,'LOCALAPPDATA':folder})
                    async with stdio_client(params) as (reader,writer):
                        async with ClientSession(reader,writer) as client:
                            await client.initialize(); tools=await client.list_tools()
                            self.assertIn('save_lighting_work',[t.name for t in tools.tools])
                            self.assertIn('computer_volume_status',[t.name for t in tools.tools])
                            self.assertIn('set_computer_volume',[t.name for t in tools.tools])
                            result=await client.call_tool('set_lighting',{'brightness':41})
                            self.assertFalse(result.isError); self.assertEqual((result.structuredContent or json.loads(result.content[0].text))['action'],'scene')
                            result=await client.call_tool('save_lighting_work',{'name':'测试作品','steps':[{'seconds':4,'scene':{'brightness':30}}]})
                            self.assertFalse(result.isError); self.assertTrue((result.structuredContent or json.loads(result.content[0].text))['saved'])
                            result=await client.call_tool('list_lighting_works',{})
                            self.assertEqual((result.structuredContent or json.loads(result.content[0].text))['works'][0]['name'],'测试作品')
                finally: server.close()
        with tempfile.TemporaryDirectory() as folder: asyncio.run(run(folder))

if __name__=='__main__': unittest.main()
