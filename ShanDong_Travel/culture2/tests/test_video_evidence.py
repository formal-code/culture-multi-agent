"""Regress the saved semicolon quotation failure without paid calls/network."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from culture.model import review_asset, validate_video_evidence
from culture.types import Article, Media


class VideoEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.article = Article("u", "青岛崂山：云海奇观 宛如仙境",
            "您的浏览器暂时无法播放此视频。 近日，青岛崂山风景名胜区惊现云海景观。", [])
        self.media = Media("u.mp4", "video")
        self.quote = "青岛崂山：云海奇观 宛如仙境；近日，青岛崂山风景名胜区惊现云海景观。"

    def review(self, quote, decision="keep", status="match"):
        client = Mock()
        client.complete.return_value = json.dumps({
            "description": "据来源文章，这是青岛崂山云海景观视频。",
            "decision": decision, "reason": "来源主题明确",
            "requirement_status": status, "requirement_evidence": quote, "uncertainties": []})
        result = review_asset(client, "video", Path("unused.mp4"), self.article,
                              self.media, {"targets": ["崂山"]})
        client.complete.assert_called_once()
        return result

    def test_saved_two_verbatim_quotes_are_verified_independently(self):
        result = self.review(self.quote)
        self.assertEqual(result["decision"], "keep")
        self.assertEqual(result["model_decision"], "keep")
        segments = result["evidence_validation"]["segments"]
        self.assertEqual([s["source_field"] for s in segments], ["article_title", "article_text"])
        for segment in segments:
            text = self.article.title if segment["source_field"] == "article_title" else self.article.text
            self.assertEqual(text[segment["start"]:segment["end"]], segment["text"])
        self.assertTrue(result["visuals_unverified"])

    def test_fabricated_segment_is_never_dropped_or_accepted(self):
        for quote in (self.quote + "；现场可见日照金山",
                      self.article.title + "；崂山夜间灯光秀",
                      "青岛；崂山；云海"):
            with self.subTest(quote=quote):
                result = self.review(quote)
                self.assertEqual(result["decision"], "review")
                self.assertEqual(result["model_decision"], "keep")
                self.assertEqual(result["evidence_validation"]["status"], "unverified")

    def test_passing_quotes_do_not_promote_model_review_or_reject(self):
        for decision in ("review", "reject"):
            with self.subTest(decision=decision):
                self.assertEqual(self.review(self.quote, decision)["decision"], decision)

    def test_target_uncertainty_still_prevents_keep(self):
        self.assertEqual(self.review(self.quote, status="uncertain")["decision"], "review")

    def test_single_contiguous_quote_is_preserved(self):
        self.assertEqual(self.review("近日，青岛崂山风景名胜区惊现云海景观。")["decision"], "keep")

    def test_empty_wrong_type_and_cross_field_splice_are_unverified(self):
        for quote in (None, [], "", self.article.title + " " + self.article.text):
            with self.subTest(quote=quote):
                self.assertEqual(validate_video_evidence(quote, self.article, self.media)["status"],
                                 "unverified")

    def test_single_quote_with_original_semicolon_does_not_need_splitting(self):
        self.article.text = "云海翻涌；山峰耸立。"
        result = validate_video_evidence(self.article.text, self.article, self.media)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(result["segments"]), 1)

    def test_two_quotes_from_same_field_are_valid(self):
        self.article.text += "远处山峰浮现。"
        result = validate_video_evidence("近日，青岛崂山风景名胜区惊现云海景观。；远处山峰浮现。",
                                         self.article, self.media)
        self.assertEqual(result["status"], "verified")


if __name__ == "__main__":
    unittest.main()
