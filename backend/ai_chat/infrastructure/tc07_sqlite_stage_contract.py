"""Exact pending-only SQLite transport contract for the bounded TC07 unit."""
from __future__ import annotations
import base64, hashlib, json, re
from datetime import date
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse
from django.conf import settings
from django.db import connections

STAGE_AUTH_RELATIVE_PATH = Path("output/r3_g2_ui_20261007/full_runtime_enable001/root_tc07_one_sqlite_stage_contract_authorization001.json")
STAGE_AUTH_SHA256 = "6cf14d2c675544741ff67c9ec9a88171bfe52c7f5522cb04de6864c86befe35c"
PRODUCT_FILENAME = "tc07_mml_underwriter_current_chat_manifest001.json"
PRODUCT_SHA256 = "923f04ad76b282b86c308f2726a7befe093c762b34de8e9923ae94ee357abcfc"
DATA_SHA256 = "78a7884dbef166f7d40eaf39d0e53bb9f4c0bfcdb845d7359bb5a68257579ce1"
DATA_MANIFEST_RELATIVE_PATH = Path("output/r3_g2_ui_20261007/full_runtime_enable001/tc07_mml_underwriter_chat_candidate001/data/candidate_tc07_mml_best_efforts_underwriter_chat_manifest001.json")
CANONICAL_SHA256 = "000c510f83b8c3ebf2214dabaa035cbea44474da269a0acfdf1d22affec480b6"
NATIVE_ANSWERS_SHA256 = "b19b07fb7df46405b0350f5b4a6eae7e9a2b56c9bd97d66275225f3d454ca2e7"
FORMAL_ACCEPTANCE_SHA256 = "19e4c28ab1a5ee10186010bac4a4c0280e8fc4632612f89cbc7f3e1329eb9f0a"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"
class TC07StageContractError(ValueError): pass

def _sha(raw: bytes) -> str: return hashlib.sha256(raw).hexdigest()
def _json(value: Any) -> bytes: return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
def _project_root() -> Path: return Path(settings.BASE_DIR).resolve().parent
def _read_json(path: Path, digest: str, label: str):
    try:
        raw=path.read_bytes(); value=json.loads(raw.decode("utf-8"))
    except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc: raise TC07StageContractError(label+"_unreadable") from exc
    if _sha(raw)!=digest or not isinstance(value,dict): raise TC07StageContractError(label+"_pin_mismatch")
    return raw,value

def _read_auth():
    root=_project_root(); path=(root/STAGE_AUTH_RELATIVE_PATH).resolve()
    try: path.relative_to(root)
    except ValueError as exc: raise TC07StageContractError("stage_auth_path_invalid") from exc
    raw,auth=_read_json(path,STAGE_AUTH_SHA256,"stage_auth")
    storage=auth.get("storage_partition"); state=auth.get("expected_state")
    if (auth.get("schema")!="g2-root-tc07-one-bounded-sqlite-stage-contract-authorization/v1"
        or auth.get("status")!="AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW"
        or auth.get("source_ticker")!="MML" or auth.get("native_query_ticker")!="MML"
        or auth.get("source_document_partition_ticker")!="MML"
        or auth.get("source_document_partition_is_role_entity_alias") is not False
        or auth.get("source_reporting_scope")!="unknown"
        or auth.get("source_native_artifact_change_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("actual_stage_requires_root_candidate_gate") is not True
        or auth.get("genuine_worker_full_packet_required_before_stage") is not True
        or auth.get("full_factory_service_required_before_apply") is not True
        or not isinstance(storage,dict) or not isinstance(state,dict)
        or storage.get("tenant_key")!="public" or storage.get("corpus_id")!="g2-bounded-chat-test-20261007"
        or storage.get("storage_partition_ticker")!="TC07" or storage.get("report_type")!="g2_test_snapshot_tc07_mml_named_best_efforts_underwriter"
        or storage.get("period_end_value")!="2026-10-08" or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated") is not True or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or storage.get("version_id")!="g2ui-tc07-000c510f83b8c3ebf2214dabaa0"
        or state.get("lifecycle")!="staged" or state.get("mechanical_acceptance")!="pending"
        or state.get("retrieval_acceptance")!="pending" or state.get("answer_acceptance")!="pending"
        or state.get("is_active") is not False or state.get("published_at") is not None
        or state.get("source_authority_status")!="NOT_VERIFIED" or state.get("factual_authority_verified") is not False
        or state.get("human_direct_fact_approval") is not False or state.get("complete_source_coverage") is not False):
        raise TC07StageContractError("stage_auth_scope_invalid")
    return auth,_sha(raw),path

def _read_pin(pin: Mapping[str,Any],label: str):
    if not isinstance(pin,Mapping) or not isinstance(pin.get("path"),str) or not isinstance(pin.get("sha256"),str): raise TC07StageContractError(label+"_pin_invalid")
    raw=Path(pin["path"]).read_bytes()
    if _sha(raw)!=pin["sha256"].lower(): raise TC07StageContractError(label+"_sha_mismatch")
    try: value=json.loads(raw.decode("utf-8")) if pin.get("format","json")=="json" else None
    except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise TC07StageContractError(label+"_json_invalid") from exc
    return raw,value

def _load_profile(rule):
    from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import load_registered_profile, _same_rule
    manifest, support=load_registered_profile()
    registered=support["rule"]
    if not _same_rule(rule,registered): raise TC07StageContractError("registered_rule_mismatch")
    return manifest,support["data_profile"],support

def _validate_product(manifest,manifest_path,manifest_raw,rule,auth,profile):
    mp=profile["manifest"]; pins=mp["artifact_pins"]; storage=auth["storage_partition"]
    if (_sha(manifest_raw)!=PRODUCT_SHA256 or manifest_path.name!=PRODUCT_FILENAME
        or manifest.get("schema")!="g2-temporary-chat-source-manifest/v1"
        or manifest.get("candidate_status")!="ROOT_REVIEW_REQUIRED_PENDING_INACTIVE"
        or manifest.get("current_chat_accepted") is not False or manifest.get("registry_approved") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("storage_partition")!=storage or manifest.get("ticker")!="TC07"
        or manifest.get("native_ticker") is not None or manifest.get("source_ticker")!="MML"
        or manifest.get("native_query_ticker")!="MML" or manifest.get("source_reporting_scope")!="unknown"
        or manifest.get("source_authority_status")!="NOT_VERIFIED" or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False or manifest.get("coverage_status")!="partial"
        or manifest.get("complete_source_coverage") is not False): raise TC07StageContractError("product_manifest_scope_invalid")
    for key in ("period_end","observed_as_of","source_known_as_of","official_known_as_of","publication_at","valid_from","valid_to"):
        if key not in manifest or manifest.get(key) is not None: raise TC07StageContractError("product_clock_invalid:"+key)
    source=profile["artifacts"]["source_canonical"]; native=profile["artifacts"]["native_answers"]
    docs=source.get("documents",[]); assertions=source.get("assertions",[])
    selected_source_ids=manifest.get("source_projection",{}).get("selected_assertion_ids")
    if (_sha(_json(native))!=manifest["native_packet_contract"]["semantic_sha256"]
        or len(docs)!=1 or docs[0].get("ticker")!="MML" or len(assertions)!=1
        or not isinstance(selected_source_ids,list) or len(selected_source_ids)!=1
        or assertions[0].get("id")!=selected_source_ids[0]
        or assertions[0].get("predicate")!="UNDERWRITES_ISSUANCE"
        or assertions[0].get("ticker") not in (None,"") or assertions[0].get("native_ticker") not in (None,"")):
        raise TC07StageContractError("source_native_scope_invalid")
    if (manifest.get("approved_native_query")!=mp.get("approved_native_query")
        or manifest.get("queries")!=[mp.get("approved_native_query")]
        or manifest.get("source_projection",{}).get("canonical_raw_sha256")!=CANONICAL_SHA256
        or manifest.get("native_packet_contract",{}).get("raw_native_answers_sha256")!=NATIVE_ANSWERS_SHA256
        or rule.get("g2_tc07_mml_underwriter_chat") is not True
        or rule.get("sha256")!=PRODUCT_SHA256 or Path(str(rule.get("manifest_path"))).resolve()!=manifest_path.resolve()
        or rule.get("staging_authorization_sha256")!=STAGE_AUTH_SHA256
        or rule.get("canonical_sha256")!=CANONICAL_SHA256 or rule.get("native_answers_sha256")!=NATIVE_ANSWERS_SHA256
        or rule.get("source_ticker")!="MML" or rule.get("native_query_ticker")!="MML" or rule.get("native_ticker") is not None
        or rule.get("storage_partition")!={k:v for k,v in storage.items() if k!="version_id_max_length"}):
        raise TC07StageContractError("registry_or_source_binding_invalid")
    # The durable envelope carries the exact importer declarations; it is not a replacement review decision.
    cfg=profile["artifacts"]["native_config"]
    components=cfg.get("components"); entry=cfg.get("entrypoint_pin")
    if not isinstance(components,dict) or len(components)!=13 or not isinstance(entry,dict): raise TC07StageContractError("native_component_manifest_invalid")
    if manifest.get("components")!=components or manifest.get("entrypoint")!=entry: raise TC07StageContractError("product_component_binding_invalid")

def _profile_raw(profile,key):
    pin=profile["manifest"]["artifact_pins"][key]
    raw,_=_read_pin(pin,key)
    return raw,pin

def _expected_snapshot(manifest_path,manifest_raw,manifest,rule,auth,auth_sha,auth_path,profile):
    canonical_raw,canonical_pin=_profile_raw(profile,"source_canonical")
    native_raw,native_pin=_profile_raw(profile,"native_answers")
    formal_raw,formal_pin=_profile_raw(profile,"source_native_acceptance")
    bundle_raw,bundle_pin=_profile_raw(profile,"ordinary_review_bundle")
    snapshot_raw,snapshot_pin=_profile_raw(profile,"review_evidence_snapshot")
    config_raw,config_pin=_profile_raw(profile,"native_config")
    index_raw,index_pin=_profile_raw(profile,"ordinary_review_index")
    try:
      native_config=json.loads(config_raw.decode("utf-8"))
      review_export_sha256=str(native_config.get("review_export_sha256") or "").lower()
      configured_bundle=Path(str(native_config.get("review_bundle") or "")).resolve()
      pinned_bundle=Path(str(bundle_pin.get("path") or "")).resolve()
    except (UnicodeDecodeError,json.JSONDecodeError,OSError,TypeError,ValueError) as exc:
      raise TC07StageContractError("native_review_export_config_invalid") from exc
    if (not re.fullmatch(r"[0-9a-f]{64}",review_export_sha256)
        or configured_bundle!=pinned_bundle):
      raise TC07StageContractError("native_review_export_pin_mismatch")
    data_manifest_path=_project_root()/DATA_MANIFEST_RELATIVE_PATH
    try: data_manifest_raw=data_manifest_path.read_bytes()
    except OSError as exc: raise TC07StageContractError("data_manifest_unreadable") from exc
    if _sha(data_manifest_raw)!=DATA_SHA256: raise TC07StageContractError("data_manifest_sha_mismatch")
    expected={
      "schema":SNAPSHOT_SCHEMA,"manifest_sha256":_sha(manifest_raw),"canonical_sha256":_sha(canonical_raw),
      "manifest":manifest,"storage_partition":auth["storage_partition"],
      "manifest_source":{"filename":manifest_path.name,"sha256":_sha(manifest_raw),"base64":base64.b64encode(manifest_raw).decode("ascii")},
      "tc07_data_manifest":{"path":str(data_manifest_path),"sha256":DATA_SHA256,"base64":base64.b64encode(data_manifest_raw).decode("ascii")},
      "unit_key":rule["unit_key"],"canonical":{"sha256":_sha(canonical_raw),"base64":base64.b64encode(canonical_raw).decode("ascii")},
      "review_bundle":{"sha256":_sha(bundle_raw),"base64":base64.b64encode(bundle_raw).decode("ascii")},
      "review_bundle_path":str(bundle_pin["path"]),"review_export_sha256":review_export_sha256,
      "review_evidence_snapshot":{"path":str(snapshot_pin["path"]),"sha256":snapshot_pin["sha256"]},
      "ordinary_review_index":{"sha256":_sha(index_raw),"base64":base64.b64encode(index_raw).decode("ascii")},
      "native_answers":{"sha256":_sha(native_raw),"base64":base64.b64encode(native_raw).decode("ascii")},
      "native_config":{"sha256":_sha(config_raw),"base64":base64.b64encode(config_raw).decode("ascii")},
      "formal_source_native_acceptance":{"sha256":_sha(formal_raw),"base64":base64.b64encode(formal_raw).decode("ascii")},
      "source_pdf_original":{"path":str(profile["manifest"]["artifact_pins"]["source_pdf_original"]["path"]),"sha256":profile["manifest"]["artifact_pins"]["source_pdf_original"]["sha256"]},
      "review_snapshot_at":str(profile["manifest"].get("review_snapshot_as_of") or ""),
      "query_templates":profile["manifest"]["queries"],"entrypoint":manifest["entrypoint"],"components":manifest["components"],
      "source_ticker":"MML","native_source_ticker":None,"native_query_ticker":"MML",
      "source_document_partition_ticker":"MML","source_document_partition_is_role_entity_alias":False,
      "source_reporting_scope":"unknown","synthetic_only":False,"source_authority_status":"NOT_VERIFIED",
      "factual_authority_verified":False,"complete_source_coverage":False,"human_direct_fact_approval":False,
      "coverage_status":"partial","period_end":None,"observed_as_of":None,"source_known_as_of":None,
      "publication_at":None,"valid_from":None,"valid_to":None,"lifecycle":"staged","is_active":False,
      "staging_authorization":{"path":str(auth_path),"sha256":auth_sha,"status":auth["status"],"human_direct_fact_approval":False},
    }
    return expected

def expected_tc07_metadata(payload):
    doc=payload["document"]; snap=payload["snapshot"]; ms=payload["manifest_sha256"]
    return {
      "source_document_id":doc["id"],"source_version_id":doc["source_version_id"],
      "source_document_ids":[doc["id"]],"source_version_ids":[doc["source_version_id"]],
      "approved_manifest_sha256":ms,"test_unit_key":payload["manifest_rule"]["unit_key"],
      "source_time_basis":"source_disclosed_role_without_observation_date",
      "source_ticker":"MML","g2_native_source_ticker":None,"native_query_ticker":"MML",
      "g2_ui_partition_ticker":"TC07","source_document_partition_ticker":"MML",
      "source_document_partition_is_role_entity_alias":False,"source_reporting_scope":"unknown",
      "official_publication_verified":False,"rights_verified":False,"full_pdf_stored":False,
      "source_authority_status":"NOT_VERIFIED","factual_authority_verified":False,
      "complete_source_coverage":False,"human_direct_fact_approval":False,
      "staging_authorization_sha256":payload["staging_authorization_sha256"],
      "tc07_data_manifest_sha256":payload["profile_sha256"],
      "source_known_as_of":None,"publication_at":None,"observed_as_of":None,"valid_from":None,"valid_to":None,
      "g2_ui_snapshots_by_manifest":{ms:snap},"g2_ui_snapshot":snap,
    }

def build_tc07_import_payload(manifest_path,*,manifest_raw,manifest,rule):
    from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import _load_registered_profile,_same_rule
    auth,auth_sha,auth_path=_read_auth()
    path=Path(manifest_path).resolve()
    if _sha(manifest_raw)!=PRODUCT_SHA256 or path.name!=PRODUCT_FILENAME or json.loads(manifest_raw.decode("utf-8"))!=manifest:
        raise TC07StageContractError("product_manifest_pin_invalid")
    current_rule,data_profile=_load_registered_profile()
    if not _same_rule(rule,current_rule): raise TC07StageContractError("registry_rule_mismatch")
    _validate_product(manifest,path,manifest_raw,rule,auth,data_profile)
    snap=_expected_snapshot(path,manifest_raw,manifest,rule,auth,auth_sha,auth_path,data_profile)
    canonical=data_profile["artifacts"]["source_canonical"]
    return {"tc07_stage":True,"manifest":manifest,"manifest_rule":dict(rule),"manifest_raw":manifest_raw,
      "canonical":canonical,"canonical_raw":base64.b64decode(snap["canonical"]["base64"]),
      "document":canonical["documents"][0],"profile":data_profile["manifest"],
      "profile_sha256":data_profile["manifest_sha256"],"profile_packet":data_profile,
      "native_answers":data_profile["artifacts"]["native_answers"],"snapshot":snap,
      "manifest_path":str(path),"manifest_sha256":_sha(manifest_raw),"storage_partition":dict(auth["storage_partition"]),
      "staging_authorization":auth,"staging_authorization_sha256":auth_sha,
      "corpus_id":auth["storage_partition"]["corpus_id"],"version_id":auth["storage_partition"]["version_id"],
      "storage_period_end":auth["storage_partition"]["period_end_value"]}

def _database_alias_matches_authorization(alias,authorization):
    permitted=str(authorization.get("permitted_database_path") or "")
    if not permitted or str(getattr(settings,"AI_CHAT_G2_UI_TEST_DATABASE_ALIAS","default"))!=alias:return False
    try:
        db=connections[alias].settings_dict
        return db.get("ENGINE")=="django.db.backends.sqlite3" and Path(str(db.get("NAME") or "")).resolve()==Path(permitted).resolve()
    except (KeyError,OSError,RuntimeError,TypeError,ValueError):return False

def verify_exact_tc07_staged_envelope(*,rule,profile,using):
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion
        auth,_,_=_read_auth()
        if not _database_alias_matches_authorization(using,auth):return False
        path=Path(str(rule.get("manifest_path") or "")); raw=path.read_bytes(); manifest=json.loads(raw.decode("utf-8"))
        payload=build_tc07_import_payload(path,manifest_raw=raw,manifest=manifest,rule=rule)
        if payload["profile_sha256"]!=profile.get("manifest_sha256"):return False
        storage=auth["storage_partition"]; period=date.fromisoformat(storage["period_end_value"])
        versions=list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
          document__tenant_key=storage["tenant_key"],document__corpus_id=storage["corpus_id"],
          document__ticker=storage["storage_partition_ticker"],document__period_end=period,
          document__report_type=storage["report_type"],document__consolidated=storage["consolidated"]))
        if len(versions)!=1:return False
        v=versions[0]; d=v.document; doc=payload["document"]; metadata=expected_tc07_metadata(payload)
        source_uri=str(doc.get("source_uri") or ""); source_file=Path(urlparse(source_uri).path).name
        if not source_file:return False
        return bool(d.tenant_key==storage["tenant_key"] and d.corpus_id==storage["corpus_id"] and d.ticker=="TC07"
          and d.period_end==period and d.report_type==storage["report_type"] and d.consolidated is True and d.language=="vi"
          and v.version_id==storage["version_id"] and v.source_sha256==doc["source_sha256"]
          and v.content_sha256==_sha(payload["canonical_raw"]) and v.source_uri==source_uri and v.source_file==source_file
          and v.page_count==0 and v.parser_version=="tc07-sqlite-stage/1" and v.normalizer_version=="tc07-sqlite-stage/1"
          and v.chunker_version=="tc07-sqlite-stage/1" and v.lifecycle==KnowledgeDocumentVersion.Lifecycle.STAGED
          and v.mechanical_acceptance==v.retrieval_acceptance==v.answer_acceptance=="pending"
          and v.is_active is False and v.published_at is None and v.source_metadata==metadata
          and "human_approval_sha256" not in metadata and "human_approval_id" not in metadata)
    except (AttributeError,KeyError,OSError,TypeError,ValueError,TC07StageContractError):return False
