import unittest
from backend.api.reading_import_routes import extract_html_article


class ReadingImportTest(unittest.TestCase):
    def test_body_only_and_nested_paragraphs_are_not_duplicated(self):
        result = extract_html_article('''<html><head><title>Site</title></head><body>
        <header>Site navigation</header><nav>Menu</nav><main><article>
        <header><h1>Actual title</h1></header><p>Article about cookies and sharing.</p>
        <div class="newsletter"><p>Subscribe now</p></div>
        <div id="related-posts"><p>Other stories</p></div>
        <div hidden><p>Hidden menu</p></div>
        <blockquote><p>One quotation.</p></blockquote><ul><li><p>One item.</p></li></ul>
        </article></main><footer>Copyright</footer></body></html>''')
        self.assertEqual(result['title'], 'Actual title')
        self.assertEqual(result['text'], 'Actual title\n\nArticle about cookies and sharing.\n\nOne quotation.\n\nOne item.')

    def test_plain_main_and_unstructured_page_fallback(self):
        self.assertEqual(extract_html_article('<main><p>First.</p><p>Second.</p></main>')['text'], 'First.\n\nSecond.')
        self.assertEqual(extract_html_article('<body>Readable text</body>')['text'], 'Readable text')


if __name__ == '__main__':
    unittest.main()
