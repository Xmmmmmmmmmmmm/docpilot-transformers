"""Declared Chinese-to-English lexical additions; no translation API or answer routing."""
from .retrieval import Searcher

POLICY = 'zh_generation_terms_v3'
ADDITIONS = {
    '解码': 'decode batch_decode',
    '提示词': 'prompt',
    '原始输入': 'input prompt',
    '新生成': 'generated',
    '回复': 'reply response',
    '输入长度': 'input length',
}

# Declared intent vocabulary, not question IDs or document-specific routing.
INTENTS = {
    '不等长': 'uneven lengths padding',
    '变长': 'uneven lengths padding',
    '长度不一': 'uneven lengths padding',
}


class BilingualSearcher(Searcher):
    def search(self, query, version, k=5, expand=True):
        matches = [{'term': term, 'english': value} for term,value in ADDITIONS.items() if expand and term in query]
        intents = [{'term': term, 'english': value} for term,value in INTENTS.items() if expand and term in query]
        extra = ' '.join(m['english'] for m in matches+intents)
        combined = query + (' ' + extra if extra else '')
        result = super().search(combined, version, k=k, expand=expand)
        result.update(query=query, lexical_expansion={
            'policy': POLICY, 'status': 'disabled' if not expand else 'applied' if matches else 'no_matches',
            'matches': matches, 'intent_matches': intents,
            'context_terms': sorted({word for match in intents for word in match['english'].split()}),
            'vector_query_changed': False, 'model_calls': 0})
        if intents:
            result['lexical_expansion']['status'] = 'applied'
        return result
