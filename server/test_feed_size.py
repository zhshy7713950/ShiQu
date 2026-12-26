import unittest

from server.extract import LIMIT, feed_size_limit, parse_feed


class FullTextFeeds(unittest.TestCase):
    def test_large_wechat_feed(self):
        url = "https://wechat2rss.xlab.app/feed/" + "a" * 40 + ".xml"
        xml = b"<rss><channel><item><title>AI</title><link>https://example.org/</link></item></channel></rss>"
        data = xml.ljust(LIMIT + 1)
        self.assertEqual(len(parse_feed(data, 1, "AI", url)), 1)
        with self.assertRaisesRegex(ValueError, "大小限制"):
            parse_feed(xml.ljust(5_000_001), 1, "AI", url)
        for other in ("", url + ".html", url.replace(".app/", ".app.example.org/")):
            self.assertEqual(feed_size_limit(other), LIMIT)
            with self.assertRaisesRegex(ValueError, "大小限制"):
                parse_feed(data, 1, "AI", other)
