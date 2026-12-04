"""Optional exact-term reranking. No model, labels, or file-specific routing."""
from .retrieval import tokens

# Remove common prose and literal values, not a curated query-to-document map.
STOP_WORDS = frozenset('true false none auto cuda cpu pt and or the a to of in is for with how what why model hugging face'.split())
POLICY = 'explicit_terms_v1'


def explicit_terms(query):
    """Heuristic terms, not an API-name recognizer. Preserve full underscore tokens."""
    return sorted(set(tokens(query)) - STOP_WORDS)


def rerank(result, original_query, k=5):
    """Prioritize body coverage; preserve input rank for ties and original scores.

    Only the original user question supplies terms, never an LLM rewrite.
    Coverage is lexical overlap, NOT evidence entailment or confidence.
    """
    terms = explicit_terms(original_query)
    candidates = result['results']
    # Only declared local lexical intent contributes tie-break terms; never LLM rewrites.
    context = result.get('lexical_expansion', {}).get('context_terms', [])
    annotated = []
    for rank, item in enumerate(candidates, 1):
        matched = sorted(set(terms) & set(tokens(item['text'])))
        context_matched = sorted(set(context) & set(tokens(item['text'])))
        annotated.append({**item, 'base_rank': rank, 'matched_terms': matched,
                          'context_matched_terms': context_matched})
    annotated.sort(key=lambda c: (-len(c['matched_terms']), -len(c['context_matched_terms']), c['base_rank']))
    return {**result, 'mode': result['mode'] + '_terms', 'results': annotated[:k],
            'ranking': {'policy': 'explicit_terms_context_v1' if context else POLICY, 'status': 'applied' if terms or context else 'skipped_no_terms',
                        'terms': terms, 'candidate_count': len(candidates), 'cutoff': k,
                        'context_terms': context,
                        'warning': 'Exact term coverage is not semantic support; scores retain their original meaning.'}}
