from email.message import Message
import sys
from pathlib import Path
import unittest
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent import fetch_document,select_document_urls,AgentError
from test_agent import FIXTURES

class DocumentFormatTests(unittest.TestCase):
    def response(self,body,media):
        response=MagicMock();response.__enter__.return_value=response
        response.url='https://nextjs.org/docs/app/guides/upgrading/version-15'
        headers=Message();headers['Content-Type']=media+'; charset=utf-8';response.headers=headers
        response.read.return_value=body.encode('utf-8');return response
    def test_markdown_official_response_is_read_without_frontmatter(self):
        text='---\ntitle: Upgrade to 15\n---\n'+('# fetch requests\nfetch requests are no longer cached by default. To opt into caching use force-cache. '*3)
        response=self.response(text,'text/markdown')
        with patch('agent.build_opener') as opener:
            opener.return_value.open.return_value=response
            result=fetch_document(response.url,'Next.js 15')
        self.assertEqual(result['content_type'],'text/markdown');self.assertIn('no longer cached',result['excerpt'])
        self.assertNotIn('title: Upgrade',result['excerpt']);self.assertEqual(len(result['document_sha256']),64)
    def test_html_still_reads_visible_text(self):
        response=self.response('<html><script>DO_NOT_INCLUDE</script><p>fetch requests are no longer cached by default. Explicit force-cache can select caching for individual requests.</p></html>','text/html')
        with patch('agent.build_opener') as opener:
            opener.return_value.open.return_value=response;result=fetch_document(response.url,'Next.js')
        self.assertNotIn('DO_NOT_INCLUDE',result['excerpt']);self.assertIn('force-cache',result['excerpt'])
    def test_unexpected_document_type_is_rejected(self):
        response=self.response('not a documentation page','application/octet-stream')
        with patch('agent.build_opener') as opener:
            opener.return_value.open.return_value=response
            with self.assertRaises(AgentError) as exc:fetch_document(response.url,'Next.js')
        self.assertEqual(exc.exception.code,'unsupported_document_type')
    def test_target_version_source_beats_current_docs_landing(self):
        searches=[{'kind':'global_search','items':[{'Url':'https://nextjs.org/docs/app/getting-started/caching'}]}]
        selected=select_document_urls(searches,FIXTURES['evidence'][:2],'Next.js 15 App Router')
        self.assertTrue(selected[0]['url'].endswith('/version-15'))
        self.assertEqual(selected[0]['selection'],'known_version_scoped_source');self.assertEqual(len(selected),2)

if __name__=='__main__':unittest.main()
