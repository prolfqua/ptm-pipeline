"""The kinase-library motif enrichment (MEA) as a protsea GSEA document.

The document has the same native ``gsea_result`` block that protseaR writes for fgsea results:
the result table, ranked input, gene sets, parameters, the source running scores and one-based
hit positions, so prophosqua rebuilds the result and its plots without rerunning the enrichment.
"""

from typing import Any

import numpy as np
import pandas as pd

COLUMN_TYPES = {
    "ID": "character",
    "Description": "character",
    "setSize": "integer",
    "enrichmentScore": "double",
    "NES": "double",
    "pvalue": "double",
    "p.adjust": "double",
    "qvalues": "double",
    "rank": "integer",
    "leading_edge": "character",
    "core_enrichment": "character",
}
PARAM_TYPES = {
    "pvalueCutoff": "double",
    "eps": "double",
    "pAdjustMethod": "character",
    "exponent": "double",
    "minGSSize": "integer",
    "maxGSSize": "integer",
    "seed": "integer",
    "permutation_num": "integer",
}


def _canonical_sequence_id(value: object) -> str:
    text = str(value).strip()
    if text.lower().endswith("-p"):
        text = text[:-2]
    return text.upper()


def _json_number(value: object) -> float | None:
    number = float(value)
    return number if np.isfinite(number) else None


def _result_value(row: Any, column: str, fallback: Any) -> Any:
    if row is not None and column in row and not pd.isna(row[column]):
        return row[column]
    return fallback


def mea_document(result: Any, contrast: str, category: str = "MEA") -> dict[str, Any]:
    """Return the protsea GSEA document of one MEA contrast.

    Args:
        result: kinase-library ``MeaEnrichmentResults`` of one ranked contrast.
        contrast: Contrast name for the document.
        category: Category name for the document.
    """
    ranking = result.gseapy_obj.ranking
    if not isinstance(ranking, pd.Series):
        raise TypeError("MEA JSON serialization requires one ranked contrast.")
    submitted_ids = [str(value) for value in ranking.index]
    canonical_ids = [_canonical_sequence_id(value) for value in submitted_ids]
    if len(set(canonical_ids)) != len(canonical_ids):
        raise ValueError("Sequence normalization creates duplicate ranked identifiers.")
    canonical_by_input = dict(zip(submitted_ids, canonical_ids, strict=True))
    rank_values = [_json_number(value) for value in ranking.to_numpy()]
    if any(value is None for value in rank_values):
        raise ValueError("Ranked values must be finite.")

    pool = {
        canonical_id: {
            "protein_id": canonical_id,
            "label": canonical_id,
            "input_label": submitted_id,
            "input_value": value,
            "rank": index,
        }
        for index, (canonical_id, submitted_id, value) in enumerate(
            zip(canonical_ids, submitted_ids, rank_values, strict=True),
            start=1,
        )
    }
    source_results = result.gseapy_obj.results
    result_order = [
        str(term) for term in result.enrichment_results.index if str(term) in source_results
    ]
    result_order.extend(term for term in source_results if term not in result_order)
    columns: dict[str, list[Any]] = {name: [] for name in COLUMN_TYPES}
    terms = []
    gene_sets = {}
    running_scores = {}
    hit_indices = {}

    for term in result_order:
        source = source_results[term]
        row = result.enrichment_results.loc[term] if term in result.enrichment_results.index else None
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        full_set = [str(value) for value in result.kin_sub_sets[term]]
        full_set_lookup = set(full_set)
        mapped = [value for value in submitted_ids if value in full_set_lookup]
        leading_text = _result_value(row, "Leading substrates", source.get("lead_genes", ""))
        leading = [value for value in str(leading_text).split(";") if value]
        mapped_canonical = [canonical_by_input[value] for value in mapped]
        leading_canonical = [
            canonical_by_input[value]
            for value in leading
            if value in canonical_by_input and value in full_set_lookup
        ]
        running = [_json_number(value) for value in source["RES"]]
        hits = [int(value) + 1 for value in source["hits"]]
        if len(running) != len(submitted_ids):
            raise ValueError(f"Running score length differs from ranks for {term}.")
        es = _json_number(_result_value(row, "ES", source["es"]))
        nes = _json_number(_result_value(row, "NES", source["nes"]))
        pvalue = _json_number(_result_value(row, "p-value", source["pval"]))
        fdr = _json_number(_result_value(row, "FDR", source["fdr"]))
        extremum = int(np.argmin(running) if es < 0 else np.argmax(running)) + 1
        result_row = {
            "ID": term,
            "Description": term,
            "setSize": len(mapped),
            "enrichmentScore": es,
            "NES": nes,
            "pvalue": pvalue,
            "p.adjust": fdr,
            "qvalues": fdr,
            "rank": extremum,
            "leading_edge": f"tags={source.get('tag %', '')}, list={source.get('gene %', '')}",
            "core_enrichment": "/".join(leading),
        }
        for name in COLUMN_TYPES:
            columns[name].append(result_row[name])
        gene_sets[term] = full_set
        running_scores[term] = running
        hit_indices[term] = hits
        terms.append(
            {
                "term_id": term,
                "category": category,
                "description": term,
                "enrichment_score": nes,
                "direction": "top" if nes > 0 else "bottom" if nes < 0 else "both ends",
                "fdr": fdr,
                "method": "gseapy",
                "genes_mapped": len(mapped_canonical),
                "genes_in_set": len(full_set),
                "gene_ids": mapped_canonical,
                "leading_edge_ids": leading_canonical,
            }
        )

    fitted = result.gseapy_obj
    params = {
        "pvalueCutoff": 1.0,
        "eps": 0.0,
        "pAdjustMethod": "BH",
        "exponent": float(fitted.weight),
        "minGSSize": int(fitted.min_size),
        "maxGSSize": int(fitted.max_size),
        "seed": int(fitted.seed),
        "permutation_num": int(fitted.permutation_num),
    }
    native = {
        "result": {
            "columns": columns,
            "types": dict(COLUMN_TYPES),
            "row_names": list(range(1, len(result_order) + 1)),
            "row_name_type": "integer",
        },
        "gene_sets": gene_sets,
        "params": params,
        "param_types": dict(PARAM_TYPES),
        "organism": "unknown",
        "set_type": category,
        "key_type": "sequence",
        "readable": False,
        "gene2symbol": {},
        "running_scores": running_scores,
        "hit_indices": hit_indices,
    }
    return {
        "data": {
            contrast: {
                "contrast": contrast,
                "gene_pool": pool,
                "categories": {
                    category: {
                        "category": category,
                        "contrast": contrast,
                        "terms": terms,
                        "gsea_result": native,
                    }
                },
            }
        },
        "rank_lists": {
            contrast: {
                "contrast": contrast,
                "entries": dict(zip(submitted_ids, rank_values, strict=True)),
            }
        },
    }
