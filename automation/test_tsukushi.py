import unittest
from unittest.mock import Mock

import tsukushi

BASE = 'b' * 40
HEAD = 'a' * 40


def pr(number, base=BASE, head=HEAD, ref='main', state='open'):
    return {'number': number, 'state': state, 'base': {'ref': ref, 'sha': base,
            'repo': {'full_name': tsukushi.TARGET}}, 'head': {'sha': head}}


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.checks.return_value = []
        self.client.dispatch.return_value = 123
        self.client.result.return_value = 'success'

    def test_chooses_first_unchecked_open_pr_targeting_main(self):
        self.client.open_prs.return_value = [pr(4, ref='other'), pr(9), pr(10)]
        self.client.pr.return_value = pr(9)
        self.assertEqual(tsukushi.scan(self.client), 'PR #9 success')
        self.client.dispatch.assert_called_once_with(9, BASE, HEAD)
        self.client.publish.assert_called_once_with(9, BASE, HEAD, 123, 'success')

    def test_does_not_publish_when_pr_moves(self):
        self.client.open_prs.return_value = [pr(9)]
        self.client.pr.side_effect = [pr(9), pr(9, head='c' * 40)]
        self.assertEqual(tsukushi.scan(self.client), 'PR #9 changed')
        self.client.publish.assert_not_called()

    def test_skips_exact_completed_app_result_but_not_another_base(self):
        self.client.open_prs.return_value = [pr(9)]
        self.client.checks.return_value = [{'app': {'id': tsukushi.APP_ID}, 'name': tsukushi.CHECK,
            'head_sha': HEAD, 'status': 'completed', 'conclusion': 'success',
            'external_id': tsukushi.check_id(9, BASE, HEAD)}]
        self.assertEqual(tsukushi.scan(self.client, dry=True), '')
        self.client.open_prs.return_value = [pr(9, base='c' * 40)]
        self.client.pr.return_value = pr(9, base='c' * 40)
        self.assertEqual(tsukushi.scan(self.client, dry=True), 'PR #9 unchecked')
        self.client.dispatch.assert_not_called()

    def test_pending_or_failed_infrastructure_is_not_published_as_pass(self):
        self.client.open_prs.return_value = [pr(9)]
        self.client.pr.return_value = pr(9)
        self.client.result.side_effect = RuntimeError('Infrastructure')
        with self.assertRaisesRegex(RuntimeError, 'Infrastructure'):
            tsukushi.scan(self.client)
        self.client.publish.assert_not_called()
