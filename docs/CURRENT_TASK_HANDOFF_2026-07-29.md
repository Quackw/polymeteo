## 2026-09-13 — short working handoff and sequential workflow

Read `docs/WORK_CURRENT.md` first. User requests one main block at a time, plain-language progress, explicit completion criteria, and queued side findings. Current block: remaining-heating accuracy/calibration. Latest evidence `outputs/remaining_history_replay_20260913/REPORT.md`; one completed day only, calibration not fitted, normalized observations not raw-revalidated. Do not restart completed searches or silently switch topics. Update the short card after material progress. Historical runtime notes below remain evidence of their dates, not fresh health checks.

## 2026-09-12 20:36 UTC — two research consumers migrated, isolated journals

User authorized repair of old native model identity mismatch. Runtime /opt/weather-hunt/new-chat producers native310083fa… sinceSep9 vs consumer pins971dadfd… Sep7. Installed per-service 90-research-epoch-v2.conf for weather-free-paper-strategies-v2 and weather-free-metar-stream-paper-v1. Same runners/timers, new output under originaloutput/epochs/20260912-model-310083fa. BindReadOnlyPaths policy overrides only source_model_identity (strategies) / paper_policy.source_native_identity (stream). Stream-only code bind updates BASE_POLICY_SHA256 to hash of precisely new policy; no general hash bypass. Files /opt/weather-hunt/state/server68/research-epoch-migration-20260912. Original canonical configs/code unchanged for other consumers.

Old journals contain no open exposure: strategies652 records all CLOSED/NO_ENTRY/UNFILLED maxdaySep10; stream1812 decisions,650closed +12unfilled attempts with0shares,1150NO_ENTRY maxdaySep9. Backup SQLite files saved before switch; exact old file hashes unchanged after both new runs. Thus no pending positions requiring continuation were orphaned and current dates cannot duplicate old events. New journals strict identity + primary-key dedup preserved. Strategies20:34:37 OK16newcases0fills; stream20:35:24 OK0decisions0fills. 75 baseline tests passed + candidate same-book equivalence and policy pin negative check. No actual orders or ten-city wallet changes. Local outputs/research_epoch_migration_20260912/{REPORT.md,installation.json,verification.json,...}.

IMPORTANT current research reports now in epochdirs, discovery active_epoch.json at each parent. Old latest.json + evidence.sqlite remain old together, do NOT treat their ENTRY_UNAVAILABLE status as new run. Existing native-intraday rule-cache consumer still reads oldDB intentionally (no identity mixing). Rollback remove only new dropins+daemonreload; retain journals. Scheduled long-run stability not yet established. Prior HKO goal remains blocked.

## 2026-09-12 19:53 UTC — approved cohort capacity installed

User explicitly approved previous $50/10-current proposal. New release /opt/weather-hunt/state/server68/paper-filter-transparency-v1/capacity-release-20260912, active drop-in zzzz-capacity-cohort-v1.conf. Only wallet and runner changed relative to live release. Fixed approved revision eleven_city_paper_20260912_v1: max10 current OPEN, old preserved, combined open cost incl scenario fees <=$50 using Decimal; unknown costs fail, other revisions cannot create entries. Existing per-entry $1–5, side cash, event dedup and admission retained. Policy visible in report. 10 focused assertions passed; historical same-input Seattle cap removed, duplicates retained. Service actual run19:52:29 success exit0, policy confirmed, no new entries (only admitted action Paris already seen), 4new+6old remain, 6current slots available. No live trading. Local evidence outputs/paper_cohort_capacity_20260912/{test_capacity.py,replay.json,runtime_check.json,release/}. Rollback remove only zzzz-capacity-cohort-v1.conf + daemon-reload; never revert wallet. Transparency hook remains. Old HKO goal stays blocked. Canonical root wallet is older than runtime; use saved release when editing.

## 2026-09-12 19:42 UTC — paper filter transparency installed, limits unchanged

User approved transparent funnel, separate cohort accounting, shadow filter follow-up and change log. Installed stdlib observer at /opt/weather-hunt/state/server68/paper-filter-transparency-v1/build_report.py (SHA256 9f49fb9ebd8008d58125df54a4e08ee74d42e718380894ff007e2e4e2f442c41). Added only zzzz-filter-transparency-v1.conf ExecStartPost to existing weather-ten-city-paper-executor-v1.service; failure ignored, no new timer or executor restart. Normal scheduled 19:41 cycle succeeded; same generation, 10 shadow watch cases, zero later/final results yet. Five local tests passed. Diagnostic SQLite bounded to 10,000 generations / 2,000 cases; no wallet mutation. Exact later token/size/final receipt required; absent evidence stays pending. Artifacts: outputs/paper_filter_transparency_20260912/{PLAN.md,runtime_report.json,normal_cycle.json,CHANGELOG.md,LIMIT_PROPOSAL.md}. Canonical script work/build_paper_filter_transparency_v1.py; tests/test_paper_filter_transparency_v1.py.

Open positions remain 4 current revision + 6 prior. Shared cap10 can block new candidates. Proposal NOT INSTALLED: up to10 current-cohort open positions plus existing old positions, explicit combined open-cost cap $50 including scenario fees; $1–5 entry and all other gates preserved. Can temporarily allow16 positions and changes risk composition. User requested seeing limit/threshold changes BEFORE installation; approval pending. Old HKO goal remains BLOCKED on source-equivalence evidence, not completed or resumed by this reporting task.

## 2026-09-12 19:23 UTC — goal BLOCKED on HKO external evidence

Third consecutive explicit external-blocker review: currentarchiveDailyExtract latestreceipt19:20:34 unchangedSHA22b8e03... verified19:22:46. Allother scopedcompletionrequirements evidence mapped inCOMPLETION_AUDIT; HKO NO remainsunproven. Goalblocked, NOTcomplete. Services/archivecontinue; noordersenabled. Resume when originaloperational/raw and firstpublishedDailyExtract samecompletedday canbecompared, withoutlooseningauthoritygates. Do notrepeatfixedrepairs orcreateunrequestedtimers.

## 2026-09-12 19:22 UTC — external HKO blocker review2

Actualscheduled HKO DailyExtract receipt19:20:34 payloadSHA22b8e03... verifiedfrombody, identicalpreviousparsed uptoSep10. hko_blocker_recheck_2.json local/runtime provesno comparablefinalnewrawdaysyet. Archivecontinuescollecting. Noindependentrepairleftidentifiedincompletionaudit; HKOsourceequivalencestillunproven. Count2consecutiveexplicitexternalblockerreviews inCOMPLETION_AUDIT. Onnextturn revalidateexistingarchive/evidence; ifsamegapandno meaningfulindependentwork, markgoalblocked perthreshold3, notcomplete. Do notloosenHKOgate orstartunrelatedrepairtoavoidblocked.

## 2026-09-12 19:21 UTC — HKO official documentation and first explicit external-blocker review

Official HKO opendata_intro.htm describes regional maximum of1-minute mean since midnight,10minuteupdates,provisional; regionalindex limitedvalidation. Does NOT establishidentity withDailyExtract. Saved HKO_NO_BLOCKER.md withprimarylinks and evidence requirements. NewwebopenDailyExtract failed URLsafeopen error, notproofprovideroutage orunchangeddata. OriginalrawarchivedSep12/13 vsfinaluptoSep10 lackoverlap; oldSep8-10onlyparsedsnapshots. Need currentarchive actualnewDailyExtractread/firstpublishedpairs; cannotloosenNOsourcegate. COMPLETION_AUDIT external_blocker_review_count1 aftermeaningfulcompletionaudit. Goalactive. Ifsameexternalgapvalidated twice more withnoindependentremainingwork, markblocked perpolicy, not endlessstatusloop. No newruntimeedits thisturn.

## 2026-09-12 19:19 UTC — completion audit PARTIAL; HKO NO unresolved

29candidatepaper tests rerunpassed;22core/workfiles SHA matchinstalled cooling-paper-consumer release exactly; paper/NOAA normalcycles success19:16. paper_completion_code_audit.json savedlocal+runtime. COMPLETION_AUDIT.json nowmaps8requirements toevidence. All11 hourlycurvesavailable twoactualcycles19:11/19:16; scope/oldpositions/no live proven inboundedchecks. Exitpolicy remains HOLD_TO_VERIFIED_SETTLEMENT, marksnotrealized. No arbitrarypriceexitpolicyneededtoverifyexistingwallet, but do notclaimpricesales.

OverallPARTIAL becauseHKO NO current sourceauthorityproof unresolved: Regional Weather!=Daily Extract.3parsedhistoricalmatches notrawcausalproof,DailyExtractnotyetpublishedforrawarchiveddays. Need final source evidence/mapping withoutrelaxinggates; existingHKOYESresearchstillpossible. Goalactive; do not markcompletewhileclaimingall11NOprepared. Lastturnprogresscompletionaudit; no-blockedthresholdestablished. Next inspect actualHKO archivalcoverage and whether definitiveprovider evidence canclosegap; ifnot genuineexternalwait required, stopinventing unrelatedrepairs.

## 2026-09-12 19:17 UTC — delivery + postinstall paper verified

68primary /opt/polymeteo_executor/data/day_state.json now corrected MMMX18:49 KAUS/KSEA18:53 LTAC18:50. shadow remains last-health-good oldercopy; guard onlypublishesifglobalhealthok, notproofpullfailed. Paper19:11 alreadyhadcorrectweather via downstreambinding BEFORE174repair; donotattributeits success torepair. Postinstallpaper19:16:28 nowpreserved eleven_city_readiness_1916.json:11rows,22availableGFS/ICON,MMMX18:49,ordersfalse. Confirmednormalservicecompleted afterverifiedrunningwait. UpdatedREPORT/PROGRESS. RemainingHKO NOsourceproof vsDailyExtract and completionaudit; price-exit policy HOLD_TO_VERIFIED_SETTLEMENT only (no arbitraryTPauthorized). Goalstillactive, do notkeeprecheckingfixedtimestamp withoutnewfailure.

## 2026-09-12 19:15 UTC — 174 clock repair installed; 10/10 source clocks proven

Actualrelease /opt/polymeteo_releases/20260903_early_capture_cadence_v1. polymeteo_unified SHAad069cf2e513e5531ef911945986e8a8e2eb8ece521408c268fb8bd989ba73dc; new core/awc_observation_clock_v1.py SHA9fe7e0344c3f861637c48d512adbd9132b7c9cbd23acba7caacac8e47ef86904. Backup /opt/polymeteo_executor/backups/awc-clock-20260912T1912Z/polymeteo_unified.py (original52929656...), installation.json +runtime_proof.json. Safe collector flags verified from/proc: livefalse,collectortrue,strategiessurfacesdisabled,Telegramoutboundfalse. Restartonlycollector twice: firstcorrectclock revealedoldfalse-newerstate rejection; second added narrow is_projection_correction sameprovider/sameraw/station/temp and previousobs==incomingreportTime.5migrationchecks pass; no arbitraryolderobsacceptance. FinalPID3854686 active,NRestarts0.

19:14:32 actualday_state174 ALL10airportrawtimesmatchstored; MMMX18:49,KAUS/KSEA18:53,LTAC18:50; firstseenunchanged. HKOseparateunaffected. Local awc_clock_runtime_proof.json and candidatefilesupdated. NEXT prove174publication→68pull→shadow→paper: at19:14ish68 current+shadow still19:00 forfour, despite174correct. Couldbepublicationlag or mergeclockordering; do NOTclaimendtoendcompleteyet. Check existingpublish/pull generations and merge normalization before furtherchanges. No realorders/risk/Telegram changed. Goalactive.

## 2026-09-12 19:10 UTC — exact 174 timestamp overwrite located; candidate tested

Runtimeorientation174 confirmed. Actual polymeteo-executor.service ExecStart /opt/polymeteo_executor/.venv/bin/python /opt/polymeteo_releases/current/polymeteo_unified.py; current resolves /opt/polymeteo_releases/20260903_early_capture_cadence_v1. Old /opt/polymeteo_executor/polymeteo_unified.py NOT runningcode. Actual _all_city_fast_check_metar line8578 overwrites parse_metar time from reportTime. This creates MMMX18:49→19:00 on174; mirrored by68.

Candidate /private/tmp/polymeteo_174_clock_candidate.py, helper /private/tmp/awc_observation_clock_v1.py; copies in outputs/updated_ten_paper_preparation_20260912. Sourceactual /private/tmp/polymeteo_174_actual.py. Helper chooses rawbulletin nearestreceipt, checks obsTime agreement, rejectsfuture/malformed, no reportTime fallback.6 clockcases passed inclmonthboundary; wholefilecompiles. AST extraction of EXACTactual _all_city_fast_check_metar withunchangedmeteorologicalparse fixture: before19:00 after18:49, only obs_dt/time_utc/obs_age_min changed,temp24preserved. awc_clock_wrapper_replay.json. NOT INSTALLED. Next test complete adapter/fallback consequences (rejectsbadclock), verify safe collector startup flags/currentprocess restart policy, SHA fencebackup+deploy narrowcode/helper, controlled restart only safe collector if authorized, verify174then68 paper. Do nottouchother174bots/trading orsilentlyeditunusedcanonicalfile. Previousgoalturn concreteprogress. Goalactive.

## 2026-09-12 19:06 UTC — actual MMMX clock divergence captured

New real evidence outputs/updated_ten_paper_preparation_20260912/mmmx_clock_divergence.json and same runtime goal path. Identical raw MMMX121849Z24/14: noaa_direct_intake_v1/latest.json source_observation.obs_dt18:49, received18:59:59; weather_day_state_full_shadow MMMX last_good_metar.obs_dt19:00, first_seen18:59:30. Actual /opt/weather-hunt/new-chat/core/noaa_direct_intake_v1.py already uses raw bulletin first; copied /private/tmp/noaa_direct_intake_actual.py, do NOT fix already-correct parser. run_noaa_direct_intake service actualcanonical path normal19:05 success. Need locate merge/upstream writer of rounded19:00 state (guard_day_state_full_snapshot default current /opt/polymeteo_executor/data/day_state.json), then repair bound timestamp, preserving other writes. Raw divergence proven; downstream causal effect notyetproven. Paper19:01 still MMMX17:45 and SBGR18:00 while directAWC19:00 had newer reports; nextnormalpaper shouldbechecked.

NOAA diagnostic normalcycle19:01:14 verified all10requestsSUCCESS, LTACPROVEN. Paper19:01:38 acceptedLTACsource+cooling, NO blocked only ENTRY_DEPTH_OR_SIZE_INVALID; sourceobs18:50→receipt19:01:14→decision19:01:38. No realorders. Installationreceipt normalcycle flag updated remotely. Goal remainsactive.

## 2026-09-12 18:58 UTC — NOAA per-station failure evidence repair

LTAC paper18:46 used receipt18:41:17; collector18:46 completed10 requests but journal omitted rows and latest overwritten. Exact failure type UNPROVEN; do not claim timeout. Next retained receipt18:51:10 HTTP200. Added bounded station diagnostics only to actual noaa-intraday-candidate/work/capture_noaa_intraday_v1.py; SHA12cf852979ebbb4eb18ced7168270ff107be6b1dd1613c46d35dc84de94474e3. Before4c60886... fenced; writer.lock held; backup noaa-diagnostics-backup.py in goal runtime directory; noaa_diagnostics_installation.json. No restart/gates change. Local diagnostic checks: errors preserved, raw/URL omitted, rows capped64. NEXT verify next normal collector journal after18:58, preserve result and update manifest. Goal active; all11 matrix at18:46 and report updated. HKO NO authority still unproven; no arbitrary price-exit policy implemented.

## 2026-09-12 18:47 UTC — HKO source audit + exit policy facts

No production edits thisturn. Currentcoolingpaperinstalled/proven remains. Actualwallet core/ten_city_paper_wallet_v1 hasopen/mark/settleonly: exits HOLD_TO_VERIFIED_SETTLEMENT; mark_pnl isfull-depth hypotheticalliquidation,notrealizedexit. No arbitraryTP ruleauthorized here; finalacceptance mustexplainthis, notclaimpricesalesimplemented. ActualsettlementprobeGETtimeout5sec,oneendedlocaleventpercycle/retry30min; identity/finalstatusstrict. Initialentryfailhypothesis(sizingoverminask) NOT supported: paper_entry_size_probe.json retainedactualLFPB/LTACNO booksasks_top=[],shares5,filled0. Genuineunavailableentry, donotweakenliquiditygate.

HKOproductionlatest: day2026-09-13,regionalmax28.1/current27.9, observed18:30UTC atlatestarchived18:40:35. Sourceepochconfirmed, baselineyesterday33.1; actualstationHKO. finalDailyExtractnone. ArchiveenvreadonlyselectedPOLYMETEO_SOURCE_RESPONSE_ARCHIVE=/opt/weather-hunt/new-chat/outputs/hko_response_archive, otherenvnotprinted. Bounded2MBreceiptread +4payloadSHAchecks exportedhko_source_proof.tar.gz; localhko_source_replay.json. Sep12regionalraw23:40localmax33.1; currentSep13raw02:30max28.1; DailyExtractXMLpayloadSHA22b8e03...same,onlydatesupthroughSep10. CurrentSep13andSep12 finalnotpublished. CorrectHKOresolution requiresDailyExtractAbsoluteDailyMax,0.1C,floorbucket,notVHHH/NOAA. HKOcollectoractual--min-refresh-seconds120 newerthanlocalcanonical; don'toverwrite.

hko_historical_maxima_probe.json usesbounded512KBtails3parsedarchivefiles:Sep8max32.7/Sep9max32.2/Sep10max31.9, allHKOepochconfirmed; matchespublishedDailyExtractexactly. hko_source_audit.json explicitlyPARTIAL_PROVIDER_MAPPING:olderoriginalintradayrawresponsesnotproven,3normalizedmatchesnotcalibrationorfinalauthorityproof.

NextHKOwork: decidevalidresearchoperative-maxreceipt fromrealregionalrawsameHKO/localday/native0.1C withday-epoch/attainmentproof; preserveDailyExtract-onlyfinalsettlement andexplicitprovisional-sourcewarning. Do notsilentlysetofficial_history_running_daily_max_c orpromoteregionaltabletofinal. CurrentNOHKOstilloldrole-equalityfallbackneverpasses(absentfinal), needsproperexplicitcapabilitystatus orcausalrawproof beforedeclaringall11ready. Thenfinalpercitymatrix/readinesscompletionaudit. No goalcompleteyet.

## 2026-09-12 18:39 UTC — cooling→paper condition installed and normal-cycle PROVEN

CURRENT paper release is /opt/weather-hunt/state/server68/eleven-city-paper-preparation-v1/repairs/cooling-paper-consumer-20260912. Installed18:34:39.413647UTC viaexistingzzz-eleven-city-paper-v1.conf, unitSHA6474904453e06e005f0435c9dd0583f85056d7159333a96f59b6b800827314f4; adds --peak-context /opt/weather-hunt/state/server68/outputs/atomic_probability_passport/hourly_context_v1 andretains --noaa-source-cache. Backupcooling-paper-consumer-backup/dropin+wallet+counts; receiptcooling_consumer_installation.json+mainmanifest. No restart/realorders/riskchange.

Newlocal+released core/paper_peak_evidence_v1.prepare reads existingreadercontexts, retainscontent-addressedrawhistory/curves beforeuse; optionalcorruptionclearspeakproofwithoutstoppingYES/marks/oldpositions. paper_noaa_evidence_v1.retain nowoptionalallowlistdirectory_name, defaultNOAAunchanged. peakrefs savedinSQLitegenerationevidence/report andincludedgenerationhash. Cooling assessor catchesmalformedinputfailclosed; NO uses independentlyreplayed paper_post_peak_condition_met andalwaysresearchwarningPOST_PEAK_RULE_RESEARCH_UNVALIDATED. Oldbaref.timing.post_peak_confirmed no longertrusted. Dailyfinalpeak/calibrationremainfalse. Candidate29tests+30rootmodule tests pass (overlapnotindependentcounts). Realpeak_paper_consumer_replay.json11contexts+10NOAA,10positionspreserved,duplicatesblocked,corruptpeakretentiondoesnotabort; localsettlementtransportdisabledonlyforreplay.

cooling_consumer_normal_cycle.json provesnormal18:36:28–18:37:00success:11rawcontextSHAsverifiedandSQLitegenerationrefsreadback,10oldpositions ALLnon-markfields preservedincludingcost_usd/entry (earliernarrowidentitytests usedcostNonemistakenly; this strongerproofsupersedes). RuntimecodeSHA3b01e4c6588d68bf6c38e40f4fcfd5b8f4cf1a12ad21fce276165d93a9ed4b7b. LFPB+LTAC passsource+coolingcondition;blockedonlyENTRY_DEPTH_OR_SIZE_INVALID. Researchwarningsretained;0newpositions,ordersfalse. No arbitraryfinalpeakorprofitclaim.

HKO remainsnext: actualsourceauthoritycurrentSep13 providerHKO, resolutionfieldAbsolute Daily Max in finalizedDailyExtract,precision0.1C/bucketone_decimal_floor. LiveweatherregionalHKO current27.9/running28.1 atlast18:32packet; finalNone, official_history_running_daily_max_cNone. Rolesregionalrunning vsdailyextractsettlement intentionallydifferent; VHHH mustnotreplaceHKO. Needverifyrawsourcearchive/endpointandhowNOlanehandlesprovisionalregionalmax, DO NOT silentlypromoteregionaltofinalorweakenroleproof. ActualcanonicalHKOcollector newerthanlocal(main--min-refresh-seconds120 supportedruntime,notlocal); readactualbeforeedits. HKOservice18:35:30–38success.

Goalstillactive: HKOsourceproof/explicitlimits + finalall11matrix and fullpaperentry/exit/settlement acceptanceaudit. Existingwallet maysettlement-only(exitpricejustmarks); checkactualpolicy beforeclaimingexitcomplete. Trainingrefreshscheduled18:37mayrun,don'tlaunchduplicateheavyjob. Needruntimefreshstatebeforefurtherdeploy.

## 2026-09-12 18:29 UTC — history retention repaired; causal cooling candidate replayed

Productiondeliverycollector path base/releases/20260912T1625Z/delivery/work/capture_ten_city_hourly_context_v1.py now SHA b8a486a412c326c9abb8024d35d474a29767989282f9fb5fc843fa760e79a3cc, installed18:21:40.259910UTC. Retains3h instead2h relativeprocessingclock so3hourlyreports over2h+receiptlatencycanexist. Evaluationwindow still7200relativeobservation;currentage1800 unchanged. Added retain_history and exactold/new historycompatreceipt at delivery/config/hourly_history_migration_v1.json. Oldcalcid5418fa80bdc19bfb6181a3f5130d1ec4651cbfde84999be39cb040fadaf4c9a3 → new a1fe5433d1decc2a95d30151b1a2ed3e95278a0ae67bdd46d2a45360207c4973. NoSQLiteedits; existingwriterlockheldduringfileinstall. Backup hourly-retention-backup/collector.py +state.json. Receipt hourly_retention_installation.json; mainmanifestappended.40deliverytests pass. hourly_retention_normal_cycle.json proves18:23:02newversion,ALLpriorpointspreserved,16/22modelsavailable(partialweatherfreshness), no reset. Old discardedpointsnotmagicallyrestored; hourlystationsneednextobservation or archivalrecovery.

LocalONLYcore/paper_cooling_assessment_v1.py assess(event,context,as_of): exactevent +reportclock<=asof +boundcurrent+sourcegates; sameprovider3distinctcoolingobservationsviaexistingremaining.evaluate; bothGFSICONfullremainingcurves/validclocks, maxgain<=.3; actualelapsednormalized60mintrend<=-.3,noavailable30minrise; weatherfieldsretainconfiguredmax_age_seconds capped1800 (actualenvelope1800, noartificial20mincliff); at leastonefreshweathercontextfield; existingaviationCOOLING_STARTED. Output paper_post_peak_condition_met=True onlyresearchcondition; daily_peak_final=False,calibration_validated=False,noorders. DO NOT callthisfinalpeakorvalidatedprobability. 21assessmenttests+3readerpass inclall11cities, repeatedpoll/reheat/missingendcurve/future/stale/unboundcontext. PAPER_COOLING_CONDITION.md documentsexactcriteria.

Realpacket cooling_bound_real_inputs.json asof18:26:34; actualdependencySHA matcheslocal remaining34d266... andaviation3b043a... . Replay cooling_bound_real_replay.json onlyLFPBpassesresearchcondition;LTAC/LTFM/MMMXupstreamsourcegates,otherssustainedcoolingunproven. Thisisnotadmission/tradeproof. No runtimecoolingconnectionyet. NEXT connectstoredrawpeakcontext+assessmenttoNOadmissioninactualcurrentpaperrelease (noaa-paper-consumer-20260912), replacingabsenttimingbooleanwithexplicitresearchconditionwhilekeepingwarningsandallsource/pricegates. Preserveoldpositionsonoptionalcontextfailure. ThenHKOownmaxreceipt+finalcitymatrix/fullcompletionaudit remain.

## 2026-09-12 18:18 UTC — NOAA source→paper chain PROVEN; jitter repaired

noaa_consumer_normal_cycle.json: firstnewpaper18:11:26–18:11:53 success,CPU1.36s,10rawreceipts verifiedcontentSHA+storedgenerationrefs,10oldpositionsidentitypreserved,ordersfalse. ButallNOAA FETCH_STALE: collector18:11:02 was298secafter18:06:04,lastattempt retry300skippedentirecycle; oldreceipts18:06:08 expiredatpaper18:11:29. Diagnosednotnetworkfailure.

Installedcollector retry240 (consumerfreshTTL300 unchanged)18:14:24, noaa_collector_jitter_repair.json, backupnoaa-collector-before-jitter.py. Current collectorSHA4c60886f3f54378e3346043e7784e7902bf783b5c7809882d448c4b251a9e73d.22receipt/cache/collectortests pass inclactual298secjitter regression. noaa_jitter_normal_cycle.json provesnextnormalcollector18:16:03–09requests10, paper18:16:27–57success;9currentNOAA source maximum proofs accepted CYYZ FACT KAUS KSEA LFPB LTAC LTFM SBGR ZGSZ,MMMXOBSERVATION_STALE;HKOseparate. NOpeakstillblocked. Sourcechainnowconnectedandproven,notentiregoalcomplete.

Newlocalonlycore/paper_peak_context_v1.py read_context(directory,station,day): boundedlatest2MB,SQLitemode=ro/oneBEGIN snapshot, state4MB/history<=1000, exactlyGFS+ICONcurvesreadbyhash/decompresscap1MB/identitycheck; onlyEVIDENCE_LOADED notpeak.3tests pass. Uploaded /tmp diagnosticonly andactualread11cities:all11have2curves,historycountsKAUS10 HKO11 LTFM5 KSEA10 LFPB4 CYYZ2 MMMX4 FACT2 ZGSZ2 SBGR2 LTAC4. Actualpackets peak_context_readonly_probe.json copiedlocally. No newruntimepeakcode.

NEXT: implementcausalcooling/peakreceiptfromexistingboundweather/history/fullfuturecurvesandconnectNO, preservingcalibrationresearchwarning andnotrenamingPOST_PEAK_CANDIDATE intoa validatedforecast. Investigate hourlyhistoryretention: capture_ten_city_hourly_context_v1 currentlyretainsnow-observation<=7200,whileevaluate needs3obs over<=7200relativeLATESTobs; withhourlycadence+receiptlatency2hcachemayneverhold3points. Couldneedbounded3hretention/historycompatmigration (changingcollectorcodechangescalculation_id and resetsworkingstate; preservecompatibleprovenhistory ratherthanblindreset). Verifyactualcurrentproductionbeforeanychange. HKOownsourceproofstillremaining. Finalmatrixnotdone.

## 2026-09-12 18:12 UTC — NOAA paper consumer installed, live normal run pending

ActualpaperExecStart now eleven-city-paper-preparation-v1/repairs/noaa-paper-consumer-20260912/work/run_ten_city_paper_executor_v1.py with --noaa-source-cache /opt/weather-hunt/state/server68/outputs/noaa-intraday-paper-v1/state.json. Installation18:10:28.897520UTC, receipt noaa_consumer_installation.json, mainmanifest noaa_paper_consumer. Backup noaa-paper-consumer-backup/executor-dropin.conf +wallet.json/counts.json. UnitSHA698e64e8dabdfddf750c6c221d200b05cf5f7ca54455620cd54135fe3a26a646. Previous basepaperrelease unchanged; currentrelease usescopyofactualproduction14files+newproofmodules. ProductionbeforeSHAcheckedagainstnoaa_consumer_package.json, actualcode compiled/helpok. No service restart. Rollbackdropinonly+daemonreload; neveroldwallet/SQLite.

Localrealreplay noaa_consumer_replay.json:10source receipts retained;10oldpositionsidentitypreserved;repeatgenerationduplicate;corruptgzipclearsNOAAproofbutdoesnotabortmarks/oldpositions. SettlementtransportdisabledONLYlocalreplay, notruntime. 6currentNOAA sourcegatepassed,4stale; allNOstillPEAK_NOT_CONFIRMED. Codechanging3filesonlybeforecopy dependencies verifiedagainstproductionmanifest. Actualsnapshot18:06:15 retained noaa_consumer_baseline.tar (~9.5MB). 26papertests passedbeforelastdocstringonlyedits.

Live normalpaperPID3863073 started18:11:26, activating/start atlastcheck; DO NOT launchduplicate/restart. Pollsameunit/PID; previouslatest18:06:30 notnewversionyet. Next verify newreportnoaa_evidence_status/source_refs, DBsavedreceiptreadback andwalletpreservation. Goalstillnotcomplete: lightweightcooling/peakproducer andHKOauthority, finalpercitymatrix. ExistinghourlycontextSQLite hasbounded2hhistory+curves; use it insteadreenablingoldheavyaviation timers. Any new peak rule must retainresearchstatus, sourceidentity andfuturedaycoverage; do notflipoldPOST_PEAK_CANDIDATE into validation.

## 2026-09-12 18:07 UTC — NOAA scheduled cycle proven, next consumer wiring

Firstnormal NOAAservice18:06:04–18:06:10 success afterladder18:05:34–18:06:04; CPU0.397399sec. MemoryPeak unavailable, do notclaimmeasuredmemory/swap. noaa_collector_normal_cycle.json10HTTP/tableSUCCESS:6fresh KAUS93F KSEA62F LTFM25C LFPB26C MMMX23C LTAC32C;4OBSERVATION_STALE CYYZ FACT ZGSZ SBGR;HKOseparate. Thesearetabledaymax, notcurrenttemp. Maininstallationmanifest nowincludes history_provider_repair+noaa_intraday_collector withbackup installation-before-noaa-collector-manifest.json.

Candidateoptionalcachefailure nowisolated: paper_noaa_evidence_v1.prepare catchesmissing/corruptedoversizecache/evidence andclearsNOAAproof; doesnotstopmarks/YES/oldpositions.37module tests total (lasttargeted16pass),26papercandidate tests pass. Candidate notinstalled. Next checkfreshactualpaperreleasehashes then installsourceconsumer wbackup and --noaa-source-cache .../outputs/noaa-intraday-paper-v1/state.json; noHTTPexecutor. Stillneed realgenerationreplay+oldwalletpreservationverification and cooling/peakproducer + HKOseparateproof. Don'tmarkgoalcomplete.

## 2026-09-12 18:05 UTC — NOAA collector scheduled; paper source gate candidate tested

Installed weather-noaa-intraday-paper-v1.service via additive OnSuccess hook on weather-temperature-ladder-books.service, preserving3existingfollowers. No newtimer. Release eleven-city-paper-preparation-v1/noaa-intraday-candidate; output state/server68/outputs/noaa-intraday-paper-v1. Timeout60sec,CPU20%,MemoryHigh64M/Max96M/Swap0,2workers/8sectimeout,private tmp,protectstrict writableonlyownoutput. Receipt noaa_collector_installation.json. Nextnormalcycle18:05 expected, MUST VERIFY; no manual duplicate started. Consumer not installed.

Newcore/paper_no_source_gate_v1.py replays exactNOAAreceipt againstevent/authority andnative-roundedtablemax, checksstrictlyhigherbucket; nopeakclaim. core/paper_noaa_evidence_v1.py boundedreadcache,content-addressedgziprawreceiptsdedup/corruptioncheck retainedoutsideworkingcache.36tests gate/evidence/collector/cache/receipt pass.

Local artifact paper_candidate modified (NOT production): evaluate optional source_receipt forNOAA replaceswrongroleeqwithactualreplayedmax; HKO/WUoldbranch unchanged; peakrequirement unchanged. build accepts source_cache. executor --noaa-source-cache optional, immutable rawreferences includedgenerationkey/evidence/report, noHTTP addedtoexecutor.26candidate tests pass inclmissingreceiptcannotuseWUscalar, validNOAAcannotmanufacturepeak, syntheticpeakresearchonly, all11routing/oldpositionmark/cap10. ActualserverNOAAparsercopiedintocandidate dependencies. Need furtherconsumerrealreplay/deploy andlightweightcooling+peakproducer, HKOauthority; finalreadiness stillincomplete. Maininstallationmanifest stillneeds history-provider andcollectorreceipts appended.

## 2026-09-12 17:52 UTC — bounded NOAA collector real11scope probe succeeded

Newwork/capture_noaa_intraday_v1.py:2workers,8sectimeout,2MiBresponsecap, publictoken fetchedonceunderlock andneverpersisted;rawretention STATION/UNITS/SUMMARY codeonly; writerflock,atomicstate/latest,current-daycacheboundedroster,NOAAonlyHKOseparate. Uses receipt/cache modules.21 tests collector+cache+receipt pass. Isolatedcandidate onserver eleven-city-paper-preparation-v1/noaa-intraday-candidate withactualservercoredependenciescopied. NOT scheduled/notconnectedpaper. Singleall11run17:50:46 made10NOAArequests,allSUCCESSvalidtable;3freshKAUS91F LFPB26C MMMX23C,7observationstale underunchanged1800s;HKOseparate. Secondrun17:51:19requests0 provesrealcache. noaa_probe_all_cities.json/noaa_probe_receipts.json/noaa_real_receipt_replay.json retainrawandproof, all10replayedlocally.

Nextattachboundedsharedcollectiontoexistingappropriatejobwithoutnewheavyloop, preserve rawreceipt withpaperdecision (cachealoneisnotimmutablearchive); connectsource-alignedmaximumandcooling/timingreceipt intoNOadmissionwithtests+normalcycles. Needreadcurrentproductionbeforeedits. Peak/historyrepairsalreadyverifiedruntime. Goalactive.

## 2026-09-12 — NOAA cache policy implemented locally

Newcore/noaa_intraday_cache_v1.py refresh(previous,authority,now,fetch) injectedtransport; keysemanticexactauthority,300sretrybackoff, unchangedreceipt clocks onerrors; validatesrawtablebefore replacinggoodreceipt; stale/emptyvalidresponsesretainedtruthfully. OldlocaldaynoHTTP. No exception URL/messages retained, onlytype/status/time.18tests receipt+cache pass. NOT INSTALLED, no transport/runtimehook yet. Needboundedtransport+sharedcachewriter withfreshrawreceiptproof, thenconsumerwiring; do notmarkreadybasedonlyunit tests. Latesttests paths tests/test_noaa_intraday_cache_v1.py +receipt. Allpreviousinstalledrepairsunchanged. Goalactive.

## 2026-09-12 17:46 UTC — NOAA intraday replay receipt implemented locally

Newcore/noaa_intraday_receipt_v1.py create/replay rawproviderresponseagainstexactauthority+contract_policy/select_table. Semantic authorityhash excludesbenigncontract_fetchedtimestamp,includescontracthash/rule/provider/station/day/nativeunit/timezone. Rawhashrechecked; clocksrequest<=receipt<=asof,fetchTTL300,latestselectedobservationTTL1800 defaults, localcurrentdayrequired, freezesknowledgeatreceipttime, nativeNOAAroundingthenCprojection. No final/whole-day/peak claims.14 tests pass tests/test_noaa_intraday_receipt_v1.py coveringnativeF85, future100excluded, changedauthority/payload/provideridentity/unit, stalefetch/observation, futureclock,benignauthorityrefetch. NOT INSTALLED orconnected, no newrequests thisturn. Nextboundedcollector/cache mustretainrawreceipt andshareacrossconsumers, no newheavyoldphysicsservice. Need positive realrawreplay beyond priorprobehashonly. Peak/historyrepairsalreadyprovenruntime; goalactiveNOdelivery+timing+finalmatrixremain.

## 2026-09-12 17:42 UTC — peak/history runtime verified; direct NOAA intraday proven

peak_history_normal_check.json: normalpeak17:40 FACT18@17:00,LFPB25@17:30,LTAC24@17:20,LTFM22@17:20; futuredaynullandunusable. Normalpassport17:41:10 removesWUhistoryfromNOAA officialmaxwithprovider-mismatch reason for3. Bothinstalledrepairsverified.

Current_noaa_closeouts.json provescurrentdaysall station_day_registered_closeout_not_due; existingfinalizerdeliberatelydoesnotqueryintraday. probe_noaa_intraday.py exact_event_source_authority+core.noaa_wrh_settlement_v1.contract_policy/select_table,read-onlyNOAApublicapiKey.js thenSynoptictimeseries(eachone). noaa_intraday_probe.json at17:41: LTAC HTTP200,32C41selectednonhourly latest17:20(age21min);KAUS HTTP20090F13selectedhourly latest16:53(age48min). No keysprinted/saved. Rawbodyhashonlyretained; nextimplementationmustretainboundedrawreceipt forreplay,notjusthash. Query usedexistingpolicyfulltarget+nextdaywindow (no futureobsadmitted). Reuse exactselector/nativeunits andhourlyfilter, do not treatWU asfallbackbeforecontractdeadline.

NEXT: boundedintradayNOAAtablecollector/cache andsourceidentityreceipt intoNO; avoidnewheavyoldtimers. HKO separate regionalvsdailyextractauthorityneedsexplicitreview. Existingphysicsruleofflineexperiment2coolingLTAC/LTFM notconnectednorcalibrated. Goalstillincomplete. Maininstallationmanifest needs history_provider_repair append (peakalreadyappended).

## 2026-09-12 17:38 UTC — WU/NOAA provenance repair installed; lightweight cooling feasibility

Goal11cities active. Existing peak physics producer timers weather-aviation-enrichment-shadow/physics-shadow disabled; input journal lastmodifiedSep5 07:09. Do notreenableheavyoldtimers. Offline check_existing_cooling_rules.py applies unchanged core.aviation_weather_decision to freshboundfield/current2h history + conservative max of2remainingmodels, exact30/60mintimepoints only. Packet cooling_input_packet.json readSQLite mode=ro. Existingrules yieldCOOLING_STARTED LTAC/LTFM; othercitiesuncertainorlimited. Notconnectedruntime, nopostpeakflagpromoted. Needsfullvalidatedadapter/history/samecapture tests + oldpeakprofile constraints beforeNOadmission.

Confirmed official_history_running_daily_max_c forLTAC32 LFPB26 FACT18 camefrom WU cache (envpath outputs/wu_history_source/wu_daily_history_confirm.json), despite NOAA_WRH currenteventcontracts. Installedcanonical core/weather_market_source_contract.py17:37:38.640051Z SHA58c11f56894fe2a6ab8699cab5b55a141cab77b32096a6005789869d8cdc4c4e (beforec18767cf4a8d00187898c8a249ac9d1a85d3e3bbb63269c73bc6bca34948c4bf). NonWU branch now clears officialhistoryvalue/finalized and explicitprovider-mismatch status; retainsentireWUprovenance. RealWUcontractsunchanged. 42 tests includingnew tests/test_history_provider_authority_v1.py pass. Backup eleven-city-paper-preparation-v1/history-provider-before.py; receipt history_provider_installation.json. Needappendmainmanifest+verifynormal17:40pipeline. Earlierpeak-clock pair also awaitsnormalproducer+consumerresult; peak17:34 sawoldcompactandcorrectlynull, producer17:35willbringboundfield. Mainmanifestpeakreceipt appended. Canonicalsource localupdated but artifactairport_max_bridge/core sourceold (useactualcanonicalafterthisrepair). Do notoverwriteitfromartifact.

## 2026-09-12 17:31 UTC — bound clock producer/consumer pair INSTALLED

Real compact fixture initially exposed missing heating_inputs (all19missing), so candidate writer now preserves only temperature_c boundfield inside compactcontract. Real19-event fixture roundtrip yields11 currentday temperatures/clocks and8futuredaynull correctly (peak_bound_inputs_fixture.json, peak_bound_roundtrip.json). HKO included. Candidate positive/negative clock tests pass.

Installed17:30:43.785430UTC, SHA fenced and freezeprotectedcodeabsence checked: actual legacy-origin-20260912/work/capture_temperature_ladder_books.py SHA88e9e26390c4836f85e2ff2fe0675537dcabb09dd1cd1add5ec9aed2c64cbef9; canonicalwork/build_peak_timing_shadow.py SHA8293f4de9454c5562d9dd400ab0fdf8af05fcb00f8c633b342c1c4f59c249359. Backups eleven-city-paper-preparation-v1/peak-clock-backup/0.py and1.py; receipt peak_clock_installation.json. No restart/orders/admission changes. MUST VERIFY next producer17:35 andpeakconsumer normal cycle;17:30 producer mayalreadyloadoldsourcebeforeinstallation, transient missingboundfield correctlyunavailable. Maininstallationmanifest stillneedsappendpeakreceipt. Localcanonicalwork files older; candidatesinartifactsare actualinstalledcode. Actualnew official_peak_profile dependency saved forlocaltests. Next NOcooling producer/sourceauthority gap remains. Do notmarkgoalcomplete.

## 2026-09-12 17:28 UTC — precise floor normal cycle, peak producer diagnostic repair candidate

Ladder17:25:34–17:25:59 success and passport17:26:00–17:26:18 success after installed precision fix. precision_normal_cycle.json retained. KSEA quarantine naturally cleared by new independently bound NWS/MADIS16C at17:05 received17:18:46 (ksea_natural_recovery.json). Do not claim manual migration/repaired historical16; retain bad historical interval as invalid evidence. No need to erase current legitimate16.

NO investigation: actual peak_timing_shadow_v2 fresh17:23 but all19 rows fifth_layer_verdictNone; old post_peak_upper_no_v11_shadow report is Aug17stale. Existing timing_assessment yields0confirmed,19cooling_not_confirmed,6weather_context_not_usable,2official_peak_profile_missing (peak_producer_current.json/assessment.json). Current work/build_peak_timing_shadow.py copied to peak_timing_production.py; its fallback pairs currenttemp with highwaterclock and emptydecision. Candidate peak_timing_candidate.py binds actual heating_inputs temperature+observation+receipt+station/localday and avoids captured timestamp as weather when missing. check_peak_current_clock.py passes bound24@16:50 vsmax32@12:20, wrongstation/day/future/nan rejected including physical_context usablefalse. It requires actual newer official_peak_profile_production.py imported via testdriver; local canonical older missing build_forward_peak_index. Candidate NOT INSTALLED; need realfixture/fullscope regression before SHA-fenced install. This only fixes current clock; does NOT manufacture cooling/peak confirmation. Goal remains incomplete NO producer+source-authorized history and finalcitymatrix.

## 2026-09-12 17:24 UTC — precise floor prevention INSTALLED

Actual legacy-origin-20260912/work/capture_temperature_ladder_books.py modified atomically with beforeSHA b851bfb36b68e49343fda7269aba17bd520cf4edc9e2ebc15fe2177d941d2def ->2391b36a763340bbbeaf236ff63178ae55ad14c016193a0c58a39b6dc1b3f09d at17:21:32.912389UTC. Backup eleven-city-paper-preparation-v1/precision-floor-before.py, precision_floor_installation.json and maininstallationmanifest updated. No restart/state edits. First new planned cycle17:25 still toverify. check_precision_floor.py now covers16airportzones (HKO separate), exact15.6 retained, unknown16/warmer18 blocked. Existing KSEA quarantine16 needs archival migration receipt; archive17:00 facts binds rawsameid precise15.6 while observed_max16, prior16:55 max15.0. NO gap not yetrepaired.

## 2026-09-12 17:23 UTC — precision floor root cause reproduced and candidate repaired

Active11-city goal still incomplete. Local artifact airport_max_bridge/work/capture_temperature_ladder_books.py now binds day_max_source raw METAR BEFORE observed_floor; native T-group15.6 no longer seeded as coarse16. Candidate only, NOT INSTALLED. check_precision_floor.py real retained KSEA source regression passes: no prior ->15.6 valid; unknown prior16 remains quarantined; warmer scalar18 preserved/quarantined. Previous source binding replay also passes,32 pytest legacy-origin+alignment pass.

ksea_archive_precision_contexts.json (bounded24MB journal read, content-addressed context records reconstructed) proves16:55 observed/verified15.0,17:00 observed16.0/verified15.6/quarantine16.0 through17:15. Need exact migration receipt from these archive/source facts to repair existing16 without generic rounding tolerance. Current installation still legacy-origin-20260912; do not claim fix deployed. Next combine prevention with audited migration, SHA-fenced deployment, normal-cycle proof; then NO producer/source-history gaps remain. No trading guards or runtime changed this continuation.

## 2026-09-12 17:16 UTC — readiness recheck found KSEA precision quarantine

Read outputs/updated_ten_paper_preparation_20260912/current_readiness_1718.json (actual time17:13:57): all11 temperatures FRESH, but KSEA source gate fails again. ksea_verified_state_1716.json proves verified maximum15.6 raw KSEA121653Z T01560100; legacy market_max_by_case16.0 and quarantined_legacy_max16.0. New day-state maximum15.6/raw identity validates, parsed obs_dt17:00 differs from raw16:53 but binder correctly uses raw. Need trace origin of legacy16 before repairing; do not clear quarantine merely because rounding plausible. Earlier previous-day14.4 repair remains valid but insufficient for sustained readiness. NO still no timing producer, official history maximum missing8/11; LFPB26 FACT18 LTAC32 exist but provider identity needs verification. Current paper scheduled17:11 successful, research mode, ordersfalse; POSITION_CAP encountered, do not expand risk. New read_current_readiness.py is reusable read-only diagnostic, no runtime changes this continuation. Goal active.

## 2026-09-12 17:04 UTC — freeze identity recovered, separate old Canary gap

`freeze_normal_run.json`: scheduled17:03:45 freeze_integrity PROVEN23/23, but overall BROKEN due Canary delivery_gap1 for KSFO Sep12 TRANSITION_REQUEST_MISSING. This is outside new11. Natural lifecycle successful17:00:18 after scope hash reconciliation. Do not claim entire server green or remove recorded delivery gap. NO_GAP_ANALYSIS.json records both absent timing producer and running/settlement role comparison for next NO readiness investigation; no admission guards changed.

## 2026-09-12 17:01 UTC — source/max repairs installed; NO producer gap found

Active goal remains 11 cities incl LTAC. See `outputs/updated_ten_paper_preparation_20260912/REPORT.md` addition and PROGRESS.json. Runtime ladder now `/opt/weather-hunt/state/server68/eleven-city-paper-preparation-v1/repairs/legacy-origin-20260912/work/capture_temperature_ladder_books.py` via existing zzz-eleven-city-paper-v1 drop-in. DO NOT restore initial delivery release blindly.

ZGSZ repair: bind existing airport METAR to `_verified_operational_candidates`; current observation resolves independently of old scalar day; operational adapter can align the proven current day. KSEA repair: new `core/legacy_max_origin_v1.py`, migration and adapter reject only explicitly bound prior-day scalar (raw hash, value, time, station, previous local day). Actual original day_max source=KSEA120653Z14.4 at Sep11 23:53 but stored Sep12 00:00. Actual passport16:51:16 after repair KSEA current/max14 aligned true, no source_missing; ZGSZ current/max28 aligned true for Sep13. 69 tests + real saved-state replay. MMMX21 new16:46 METAR received16:48:43, passport16:51:16; AWC+NOAA TXT same report, prior15:46 -> hourly source gap.

Deployment omission fixed: scope hash pin in config/polymeteo_stabilization_freeze_v1.json still old10, caused drift and old natural lifecycle stop. User authorized new11, updated only that protected hash plus allowed revision with before/after/proof;23/23 PROVEN. Backup `/opt/weather-hunt/state/server68/eleven-city-paper-preparation-v1/freeze-before-eleven-city-reconcile.json`. Natural lifecycle recovered normal17:00:18. Freeze-status service last run16:58 still failed pre-reconcile; confirm next scheduled cycle. Rollback scope must restore matching freeze config together; never SQLite over newer positions. Other failed free-paper-v2 and free-metar-stream already failed before install (16:02/16:03). Post-lock-upper shadow stale-passport failure attribution still limited.

NEXT REQUIRED: NO input producer gap. Actual paper evaluator requires `final_bucket_probabilities.timing_conditioning.post_peak_confirmed`; production final distribution never emits timing_conditioning (0 of19 events at16:56). core.remaining_heating_state_v1 explicitly keeps post_peak_confirmed=False, has only POST_PEAK_CANDIDATE. Do not mark full goal done or manufacture peak/calibration proof. Need investigate valid timing producer + source-aligned official maximum and real pipeline for NO, retaining PAPER_RESEARCH_ENABLED semantics and strict source/freshness gates. YES wallet working, new CYYZ has new scope_revision. No real orders. Goal not blocked: concrete investigation remains.

## 2026-09-12 16:34 UTC — обновлённые 11 городов установлены; цель остаётся активной

Пользователь добавил Анкару к новой десятке. Рабочий scope теперь KAUS HKO LTFM KSEA LFPB CYYZ MMMX FACT ZGSZ SBGR LTAC, revision `eleven_city_paper_20260912_v1`. Согласованный релиз на 68: `/opt/weather-hunt/state/server68/eleven-city-paper-preparation-v1/releases/20260912T1625Z`. Манифест и резервные копии: `.../eleven-city-paper-preparation-v1/installation.json`. Подробности и доказательства: `outputs/updated_ten_paper_preparation_20260912/REPORT.md` и `PROGRESS.json`.

Состав принят штатным бумажным исполнителем, CYYZ открыт в бумаге с новой scope_revision. Семь прежних позиций сохранены; исторические captures/outcomes побайтово совпадают с резервной копией. Никаких real orders, изменения калибровки или увеличения лимита 10 одновременных позиций. Новая подготовка обучения успешно завершилась 16:31:45 UTC, 694 строки, 196 coverage_pass; новые города ещё без финальных обучающих исходов.

НЕ ЗАКРЫВАТЬ ЦЕЛЬ: осталось разобраться с KSEA quarantine старого максимума и ZGSZ сменой даты, измерить интервалы устаревания (особенно MMMX), завершить покомпонентную готовность. KSEA актуальная температура доходит, но market_reference_max не допускается адаптером `operational_max_migration_v1` при непроверенном legacy_max; НЕ снимать защиту и НЕ приравнивать оперативный максимум к расчётному. Точная архивная причинность пока не восстановлена. `source_gate_probe.json` содержит production-код source contract и последнюю строку ladder; ladder и passport там РАЗНЫХ generation, нельзя использовать как один атомарный снимок.

Изменения установлены через `install_release.py`, пакет `release_package.json`; повторно --activate не запускать (сработает fence). Отдельный health_patch.json уже установлен и синхронизирован локально: только диагностический список `active_city_health`, формула модели не менялась. Кандидатные release dirs в outputs — исходники установленной версии. Общий сборщик hourly охватывает 11, прежний дополнительный семигородный hook91 удалён, архив сохранён. Защитный rollback: восстановить только предыдущий scope (новые версии совместимы с ним); не переписывать SQLite старой копией. Training service сейчас завершена; её следующий таймер 18:37 UTC, повторный тяжёлый ручной запуск без новой причины не нужен.

# Polymeteo: актуальная передача задачи

## 2026-09-12 15:47 UTC — candidate airport delivery installed

Read `docs/CANDIDATE_OBSERVATION_DELIVERY_2026-09-12.md` and
`outputs/candidate_delivery_repair_20260912/REPORT.md` before changing this path.
Seven research airports share AWC batch; separate candidate diagnostic, old
active-ten scope unchanged. Actual ladder ExecStart now uses candidate-delivery-v1
release 20260912T153100Z through zz-candidate drop-in, preserving disk-growth
repair code. Bound candidate records reached canonical passport; 79 tests, 14/14
archived replay, current 6/14 (other METARs stale), active-ten 20/20.
One transient API timeout caught and last-bound-context retention added with
original clocks. No freshness/gate weakening. Installation follow-ups and narrow
rollback in artifact directory; do not overwrite actual release with local code.


## 2026-09-12 13:43 UTC — bound current observation and prompt heating diagnostics

Read `docs/OBSERVATION_DELIVERY_REPAIR_2026-09-12.md` and
`outputs/observation_delivery_repair_20260912/REPORT.md` before editing this path.
Canonical current-airport binding and precise T-group selection installed on 68.
Final hourly release is observation-delivery-v1/releases/20260912T134120Z.
Passport hook95 and US collector post-step share the bounded diagnostic writer;
score hook96 unchanged. No new timer/API/CLOB job. Final ordinary diagnostic
20/20 available; nine airport current/temperature identities matched in ordinary
passport, HKO retains own source. Versioned trend cache avoids old rounded history;
immutable runs remain. 93 tests. Source cadence/1800s freshness and canonical
five-minute market ladder unchanged. Not accuracy/profit/whole-server-health proof.
Rollback the three manifest installations in reverse order; preserve databases.

## 2026-09-11 18:10 UTC — three server68 memory repairs accepted

Read `outputs/server68_swap_repair_20260911/REPORT.md`, `ACCEPTANCE.json`, and
`ROLLBACK.md`. Current production files were captured and SHA-fenced before
installation; do not overwrite them with older local files. Complete source
and candidate copies and deployment manifests are in that artifact directory.

Source-divergence: incremental canonical hashing and compact atomic state write.
Market calibration: bounded encoding, metadata-only recovery copy, and bounded
exact comparison of the legacy projection. Roll back BOTH market modules
together; preserve the current transaction, state and journals.
Source fast-path: retain full WU proof only for target station-days, preserving
metadata and other-date diagnostics; the ordinary books builder's default is
unchanged. No memory-limit increases, source/strategy gates, live/orders/risk/TG
changes. Backups: `/opt/weather-hunt/backups/20260911T1740Z_swap_repair`.

Final 18:00:22–18:10:22 UTC sample: 10 divergence, 8 calibration and 5 fast-path
completed reports; all three have zero sampled swap/OOM/memory.max events.
Five fast-path generations matched the downstream bridge. The first ten-minute
window caught a residual market allocation and is retained as failed acceptance;
use the FINAL window. Whole-server CPU 67.65%, disk ~90%; HKO refresh and HGEFS
delivery had separate failures. The entire server is not declared healthy.

## 2026-09-08 18:25 UTC — immediate v2 trigger + error scoring

Read docs/FIVE_CITY_ERROR_SCORING_2026-09-08.md. V1 OnSuccess→v2→error scorer;
official-closeout success also→scorer, old model-context target retained.
V2 fallback15min. Verified source exit/v2 start18:24:17 same second; actual
source-ready→v2-ready13.27sec versus prior sample58.20sec. Not population p95.
New score outputs/five_city_error_score_v1: immutable forecast/evaluation labels,
cases.jsonl, closeout_requests.json; seven requests wired to existing collector.
345 rows,27 scored WSSS rows but ONE late-day historical station-day, not skill
proof. No weights fitted. Exact temp and Gamma winner separate, conflicts held.
Original model identities unchanged; source ablation currently bias-on/off only.
Registry882/691 verified. Installation drop-ins initially misplaced then corrected;
read acceptance/dropin_path_fix, not initial receipt alone. No live/risk/TG changes.

## 2026-09-08 18:03 UTC — pilot v2 installed separately

Read docs/FIVE_CITY_PILOT_V2_2026-09-08.md. Last-hour same-cycle midnight
forecast bracket and HKO own/provider maxima separated. New source consumer
weather-five-city-pilot-v2 timer60sec, one original run per execution, no API.
62-run final canary WSSS45→62, HKO10→59, no regressions; other probabilities
unchanged. HKO coverage15min start/30min gaps is uncalibrated sampling rule,
not official daily-max proof. Identity7339d4697aaa24f223bd1e2ef3d303cd25779528fd4c3f674932a25c9eac87e3.
Original pilot, execution measurement v1 and trading unchanged. V2 is NOT yet
wired into measurement v1; future execution comparison needs own v2 ready clock.
Archive replay is not execution/PnL evidence. Read acceptance.json for runtime.

## 2026-09-08 17:43 UTC — HKO dated state installed

Read docs/HKO_DATED_STATE_REPAIR_2026-09-08.md. Existing HKO collector now
stores per-local-day states, observed-only max and explicit waiting states;
historical-date request cannot rewind latest. Tests6 pass, real fetch exit0
17:43:34UTC; observed max28.6, provider day still unconfirmed, guard retained.
No claim that old pilot HKO formula is unblocked. Current user prioritizes
accurate daily maximum distribution and source latency/benefit over more APIs.
Last-hour forecast bug still needs next pilot epoch; NO_REMAINING_GRID_POINTS
after23:00 is not a proved API outage. Exact server code in
outputs/hko_day_repair_2026-09-08/candidate.py; no broad local checkout deploy.

## Актуально 2026-09-08 17:27 UTC: измерения пяти городов включены

Read docs/FIVE_CITY_MEASUREMENT_2026-09-08.md. New independent read-only consumer
weather-five-city-measurement-v1 timer60sec, own outputs/five_city_measurement_v1.
Imports prior pilot runs ONLY for latency/model availability. Prospective depth
probes start17:27:16.197969UTC, favourite bucket YES/real NO, $1/minimum enforced,
post-ready books<=120sec, entry<=600sec, exit15/60min window300sec. No fees proof,
no net PnL, not actual fills, overlapping probes not a portfolio. Do not mix this
with existing paper cohort PnL. Original pilot code/epoch unchanged. Identity
9e007e6f5795660d834f691a4f46c5e308b980226fd273870e63213ada47b4ec.
52-run canary: EFHK52 available; EHAM/LTFM48; WSSS35; HKO10. WSSS/HKO remaining
grid gaps; HKO date/running record identity failures after midnight. Not fixed
by measurement; never bypass those guards. Reports separate absence from readiness.
Installation receipt in outputs/five_city_measurement_2026-09-08/install_output.txt.

## Актуально 2026-09-08 17:17 UTC: пауза новых paper-входов применена

Read `docs/CITY_PAUSE_MIGRATION_2026-09-08.md`. Five-city new admission is now
installed on server68: WSSS/EFHK/EHAM/LTFM/HKO, boundary17:04:58.291303UTC.
Background weather and historical positions remain full-scope. Frozen paper
identities are unchanged; three free services consume projected input directories,
legacy entry paths use separate operator policy. Do NOT expand shared PAUSED_STATIONS.
Source/paper journals were not replaced. All three actual process namespaces
verified five-only; early-inertia repaired run completed17:19:58UTC exit0. Exact changed server files are in
outputs/city_pause_2026-09-08/implementation/candidate; local root legacy sources
are older, do not deploy broad checkout. Repair17:17:45 fixes early-inertia direct
import and owner-replacement paused backlog cursor. Old owner-replacement timeout
is not fixed by this admission change. Earlier sections below describe pre-install
state and are superseded by this entry. Profitability remains unproven.

## Дополнение 2026-09-08: пользователь разрешил паузу остальных городов

Read `docs/CITY_PAUSE_MIGRATION_2026-09-08.md` before implementing. User authorized
pausing new work outside WSSS/EFHK/EHAM/LTFM/HKO while retaining background weather
history and all existing-position observation/closeouts. Global pause NOT applied.
Read-only audit found mixed entry/exit consumers and open paper positions; do not
stop them wholesale, expand shared PAUSED_STATIONS, or filter held targets with
the existing ladder --station argument. Frozen free-paper identities need an
explicit migration approach. Exact server source snapshots for 12 relevant files
are in outputs/city_pause_2026-09-08/server_before/. No server mutation in this
audit. Preserve the already installed five-city pilot and prior physics pauses.

## Дополнение 2026-09-08 14:28 UTC: наблюдаемый пилот пяти городов

User approved five-city freshness/model-response pilot. Installed on verified server68:
WSSS, EFHK, EHAM, LTFM, HKO, no entries. Read
`docs/FIVE_CITY_OBSERVATION_PILOT_2026-09-08.md`. New collector/model diagnostic:
`work/run_five_city_observation_pilot_v1.py`, `core/five_city_observation_pilot_v1.py`,
policy `config/five_city_observation_pilot_v1.json`; service/timer
`weather-five-city-observation-pilot-v1`. Six bounded free GETs (two paired AWC26h,
FMI100968 t2m, HKO exact Observatory CSV, NEA S24 temperature/S24+S224 rainfall).
FMI/NEA context only, no station substitution/WRH equivalence. Fixed GFS/ICON heating
recipe, max-atom plus three unvalidated source-gap scenarios, no fitted weights.

Important correction: server ladder `weather_snapshot` intentionally selected
day_max_source_observation into current/time fields, unlike older local code.
36 old passport fields in the earlier audit do NOT prove 36 blind collectors.
Pilot distinguishes direct validated current, sampled high-water, own receipt,
forecast response and quote age. Old frozen model fields are not migrated.
Legacy obs_dt can differ from raw METAR minutes; new AWC decoder verifies them.

Pilot compact epoch14:27:54.238377UTC, identity
`e8d2b1c626eebefa0159901e4bc45359ce7e606b4cf683b4290449cbc2804ee3`.
Output `/opt/weather-hunt/state/server68/outputs/five_city_observation_pilot_v1/`
contains latest.md/json and immutable SQLite receipts/replay. Prior small pilot
epoch retained under `_epoch_before_compaction_20260908T142743Z`. Model rows identical
before/after projection; compressed passport+day-state855500→36033bytes.
11 tests pass on local/server deps, every run requires identical replay.
First compact run225280bytes, 5/5 model responses, all six source requests succeeded;
observation ages3–28min, actual receive→calculation8.1–9.5sec, publication later.
Timer180sec after completion, CPU10%, RAM160MiB,65s. DB256MiB cap/stop at90%; no history deletion.
Code657/657 and entrypoint851/851 hashes match. Final receipts/report in
`outputs/five_city_pilot_install_2026-09-08/final/`; narrow backups/rollback there.
DO NOT broad-sync old local common modules/manifests. See source coordination for new hashes.

Remaining: global five-city restriction of old calculations/new paper entries is NOT
installed; old paper cohorts/closeouts/archives unchanged. National-context benefit,
full-day stability/lag, calibration and executable profitability remain unproven.
No live/risk/orders/Telegram/paid API or heavy-physics changes. No subagents used.

## Дополнение 2026-09-08: исторический прогрев, пики и YES↔NO

User authorized archive heating/peak/city/market-lag research and explicitly also YES↔NO reversal. DONE bounded data recovery, not calibration/trading. docs/HISTORICAL_HEATING_PEAK_AND_MARKET_TURNS_2026-09-08.md; outputs/heating_peak_market_history_2026-09-08/. New builders work/build_historical_heating_peak_v1.py and work/build_historical_market_turns_v1.py.3441rawfiles→1810deduplicated sampled-complete stationdays42stations Dec4 2025–Aug23 2026→10860hourly heating targets. Physical station mismatches112files excluded,316incomplete days. Native e=F correctly converted; no night-peak filter. Raw path targets lack operational receipt attestation. Separately5129receipt-awareWUcases890stationdays29dates;1636NOAA-minusWU mixed residuals excluded from pure heating. Dataset catalog keeps new METAR preparation separate, no coefficient transfer/no new fitting.

Current market output market_v2 replaces preliminary market_v1.254coarse3harchives:2563favoriteflips,29360/40YES-NOreversal candidates228stationdays;165gross two-leg book feasible,124stale/incomplete,4minimuminvalid. Fees/original positions/sequential fills unproven, no PnL. No strict model-vs-market time ordering proven from coarse sample. Additional116coolingconfirmations109stationdays in selected NO observer. 18denseMoscowAug27archives falsify model-reversal claim: YES17 .484→.494 essentially unchanged; cooling marker13:13 then NO midpoint>.6 between13:38:09–13:40:59; broadspread .47/.82, not executable midpoint. Persisted canonical moscow-2026-08-27-cooling-market-reversal, docs/control_cases/MOSCOW_2026-08-27_COOLING_MARKET_REVERSAL.md. Registry70valid.11targeted+2registry tests; bothbuilders byte-reproduced. Server68read-only bounded archives116MBuncompressed, no new APIs or runtime changes. No subagents. Training, finer unbiased lead-lag sample, fee/position-aware forward reversal evaluation remain next; profit unproven.

## Дополнение 2026-09-08 11:44 UTC: доставка и таблица калибровки

User authorized Source Lead delivery repair and verifiable training table. See docs/SOURCE_DELIVERY_AND_CALIBRATION_DATASET_2026-09-08.md. Only server174 compute timer changed from *:0/5:35 to *:1/5:05; request finished after old compute start, causing previous-request mismatch. Backup /opt/polymeteo_executor/runtime/source_lead_schedule_repair/20260908T113557Z; new timer SHA9edc47030fdc0db1fa936c70efaae5f9e05184bf164fa79adcb91ac8a09fd3cc. Two natural cycles published11:38:07 and11:43:04; second5/5files verified,68identity651/651PROVEN. No code/limits/live/risk/orders/Telegram change. Scheduling fix only, not arbitrary-delay handshake. Other legacy timeouts/archive/freeze gaps remain.

New local work/build_free_metar_decomposition_dataset_v1.py builds sealed offline table, no daemon/fitting. Evidence outputs/source_delivery_calibration_2026-09-08/. Snapshot11:36:56:452forecasts,249rawMETARresponses,2524observations,13Gammafinals replayed. 32heating targets14station-days1date;29joint targets13station-days1date;0trainingeligible under2dayembargo. All32ready have no further observed record; insufficient regime diversity. Actual settlement source UNATTESTED, winner preserved as interval; no source-specific fitting.10tests passed, byte-identical replay. Two floating-point differences max2.78e-17 addressed only in builder with logged1e-12absolute tolerance, frozen features unchanged. Not a prospective final_max_v2 performance result. Archive expansion/calibration/future paper evaluation unfinished; profit remains unproven.

## Дополнение 2026-09-08: ремонт распределения финального максимума

По явному запросу пользователя установлен отдельный future-only probability comparator free_metar_final_max_v2 на server68. Документ: docs/FREE_METAR_FINAL_MAX_V2_2026-09-08.md; квитанции outputs/final_max_v2_repair_2026-09-08/. Новый период 10:54:49.611733 UTC, identity 2eca45685174256616b0a041f21ba4fb5791138b7ee8c5c640ecce22a83da0a1. Model: Y=max(METAR high, uncertain remaining forecast)+signed source gap; gap sigma .5/1/1.5C sensitivity only, none selected. No automatic promotion or orders. All eligible hourly forecasts included irrespective of old paper execution. No backfill of three known September 7 losses. 80 tests pass; server audit651/651 PROVEN. Timer weather-free-metar-final-max-v2.timer every5min; service10%CPU128MiB private network. First canary0 new cases/0 scores; future outcomes pending, no profit claim. Existing paper model/orders/risk/Telegram unchanged. Prior memory repair still installed. Control-case repairs updated forward_pending. Do not silently merge the new comparator with initial paper or stream paper portfolios.

## Дополнение 2026-09-08 08:16 UTC: пользователь запросил разбор нагрузки

Read-only диагностика, PROGRESS; goal ACTIVE/прибыль UNPROVEN. Ничего на сервере
не остановлено/изменено в этом turn. См. docs/SERVER_LOAD_DIAGNOSIS_2026-09-08.md.
Orientation68 PROVEN08:10:11. /proc+cgroup4snapshots08:11:22–08:11:52 (30.22s):
CPU94.2/89.6/73.7%, IOwait1.4–6%,steal.4–1.4%,swap381MiBread/237.7MiBwrite.
13–14weathercgroups; newstream paper absent all4samples. NOT a daily ranking.
Top observedCPU: stationmaxjumpbridge5.95s,passport4.62s,oldofficialcloseout4.04s,
airporttransition2.58s,fastpath2.36s,operationaledge2.25s.
Memorymaxevents closeout1523→2021 at256MiBcap; operationaledge1076→2528at160MiBcap.
NoOOMkillsinwindow.08:13:31hostMemAvailable2468864KiB(~2.35GiB).
Latercloseoutswap.current0! Don'tattributeallhostswaptoit; perunit attributionnotproven.

Server officialcloseout source SHA a89eeb54ec65a7c4d41236818dbd7acca750efc4ea49352382f18d80d970220e
DIFFERSlocaloldversion. AlreadyhasCloseoutJournalHistory/history-cache,8.38MBcache.
Fulljournal526MB butdoNOTclaimfullrescanperrun: mainlines3598–3606 useshistory.load
whenhistorycacheprovided. CurrentmultipleJSONinputs19.11/12.08/10.82/7.71MB.
Operationaledge SHA40c548a0895a0f7ac7ab44d232b13d7c4975247afa73ad2399f4d7592376771d,
state14.04MB,model4.66MB,cards44MB,lifecycle59.59MB. Runtimecodecanonicalmustfetch
beforepatch. Don'toverwriteoldwithlocalorresetexistingcache. Othercleanupthread
mayowntheseareas; inspectcoordinationbeforemutation. Useraskedhowtodealwithload;
currentturnprovidesfreshdiagnosisandorderedrepair,notblanketpermissiontostopjobs.

Outputs/server_load_audit_2026-09-08/{sample.json,summary.json,memory_probe.json}.
Samplerread-only30s,scopeexistingcgroups/max1000,pidsmax3000,no fullcmdline/secrets.
Meminfoinfirstsampleemptybecauseparserexpectedtwofields; usememory_probe.json
withactualunit-bearingmeminfo. summaryrecordsCPUlowerboundsmissshortlivedcgroups.
Allsessions39141,8723,25397finished. Nextboundphaseprofiletwooldmemoryconstrained
jobs,readerincrementality/outputequivalence then schedulingchangesifauthorized;
protectcorequotes/weather/closeoutandnewpaper. No block, goalnotcomplete.


## Дополнение 2026-09-08 08:01 UTC: stream paper установлен, первый автоматический запуск

Текущий turn PROGRESS; goal ACTIVE, прибыль UNPROVEN. Пользователь попросил сводку
«что готово / осталось / трудности»; ответить по всему проекту, не выдавать paper
исполнения за прибыль. Документ docs/STREAM_PAPER_SERVER_2026-09-08.md.

Server68 orientation PROVEN07:47:40; before07:49:07 полный audit631/631PROVEN,
RAMavailable3075MiB,load2.05/3.17/4.16,19.276GBdiskfree. Latestoldpaper07:47success,
accounting07:44success. Before и реальные исходные registry файлы в
outputs/stream_confirmed_paper_v1_2026-09-08/server_rollout/before/.
Не использовать старые локальные registry для перезаписи новых643!

New unit weather-free-metar-stream-paper-v1.service installed07:56:36.522872UTC.
OnSuccess на old weather-free-metar-paper-v1.service и old
weather-free-metar-paper-accounting-v1.service; After на оба, своего таймера нет.
Таким образом один и тот же runner читает новые finals независимо от новой погоды.
Новый output /opt/weather-hunt/state/server68/outputs/free_metar_stream_paper_v1.
CPU25%,Memory256MiB,Timeout120s,own write path,public network only, no live/risk/TG.
Backup /opt/weather-hunt/state/server68/outputs/stream_paper_install_20260908/20260908T075633.666367Z.
18 target files; postaudit643/643PROVEN. New identity
04966cdecaec8d0106a0153298e1f928fc81469ea01bc299e55da3b4f44f6b38;
policy57f57bc9f1ab90693ef348cb3bf0646e0cee7d772ef5c2d011d0e63ed7798dc1.
Freeze new production CODE and policy; do not edit under this DB identity.

Latest registry hashes07:58:47:
auditor ac4d20187defd3e3b277590338a86d5d68beb721b7dcd607b6b575c5e00e69eb;
identity501c3781cd0015b15cecf0cbd4f932c543f78f3529792571f09fd6f8903d7559;
canonicalaf75427026e7001951d4a652205dcb6a60fa181169e39c1020e9beabbcbca7c9.
Topology added two parents and deduplicates chained service rows; classifiedOBSERVER.
Stage archive36b28590939f6988f4f0337249744e6441821e256e0b28e99cfa9d1a4b6ff2c4.

Canary first07:51terminalENTRY_UNAVAILABLE stalequote,zero decisions/network.
Retry only afterfreshpacket at07:53:00, terminalsuccess07:53:34,36decisions54legs52fills,
2depthfailures,34OPEN/1UNFILLED/1PARTIAL. Canary output separate, NOT production PnL.
Canary same-receipt oldpolicy counterfactual46fills/new52,6scenarios2tokens differ,
not old actual paper journal comparison. Fully locally replayed36/54.
Pinnedwheel17.1 loaded onPython3.12,systempackagesunchanged.

First automatic07:57:49–07:58:43success; oldpaperexit07:57:49,accountingexit07:57:42,
coalescedoneunitrun.36decisions54legs52fills,34OPEN+2PARTIAL,0closed.
CYYZ/EDDM/EFHK,13unique tokens.32GET/255303B,2WS sessions,939frames607487B total,
allthreadsfinished.2unconfirmed tokens failedsourceclockregression afterresync;
firstpassolderpriorstateonly andHTTPslow. Do not silently relax gates.
Production DB1880064B SHA1822ab69159cc0e7ab2ffbe4c2a27fed01ec19806d3ae78fa816489a31fdd7c6;
latestSHA8bd19b946b6271d7ec35190fb3cf3c52335f3e7dfb9fbab2e5c4b64d6e6a8d80.
Local copies first_run/, all36/54exactreplay. No true new closed outcomes yet.

Resourcefirstpeak90320896B(~86MiB),CPU12.782749s,wall52.8s. At07:58load6.80,
07:59:56load2.83,unitinactiveMainPID0,CPUquota250ms/second,MemoryMax268435456verified.
HostCPUpressure highavg60~96.6; causal share ofnewunit UNKNOWN; do not claimnoimpact.
Need watchlatency; don'traisequotasorrelaxfreshness. No other services stopped/restarted.

Productionproofarchive server_rollout/stream-paper-first-automatic-proof.tar.gz:
2010031B/33payloadfiles+manifest,SHA3f431a5edb8b767638cfe6d322a4fc262fa39489a6dda22f4e31a799b7e0fd49.
Isolatedreplay08:01:28.611462,36decisions54fills0closedno network.
All tool sessions finished:70770,46861,38575,38816,36735,53043,4237;do notpoll.
Next verify repeat naturalruns, independence ofoutcome-driven closeout, then samecase
source/model comparative netperformance once finals arrive. Activegoalnotachieved;
no genuineblocker. Prior frozen117tests stand; no executioncode changed this turn.


## Дополнение 2026-09-08 07:45 UTC: локальное исполнение с REST/WS подтверждением

Последний короткий ответ пользователю «что такое?» был объяснением, NO PROGRESS.
Текущий goal-turn — PROGRESS: реализованы отдельный runner, проверка исполнения,
журнал сырых попыток и offline replay; сервер в этом turn не менялся. Goal ACTIVE,
прибыль UNPROVEN. См. docs/STREAM_CONFIRMED_PAPER_2026-09-08.md.

Новые файлы: core/stream_confirmed_paper_v1.py,
work/run_free_metar_stream_paper_v1.py, work/replay_free_metar_stream_paper_v1.py,
config/stream_confirmed_paper_v1.json. Базовые старые 60s policy/core/runner
проверены по прежним SHA и не менялись. Новый wrapper фиксирует старую политику
canonical SHA 21c18c04469b2439a0183846ee818b1d9e681d91e3840b609386265f0281df29.
Он меняет age ceiling только в локальной копии исполнения, после полного proof.

core/stream_book_confirmation_v1.py теперь проверяет endpoint WS, condition receipt,
отклоняет bool вместо monotonic clock. core/bounded_public_book_stream_v1.py
сохраняет все REST attempts, selected_session_by_token, shutdown error; не запускает
resync рядом с незавершённым соединением; сохраняет первую успешную книгу.
Новый runner — отдельная копия старого, собственная identity/DB, не monkeypatch.
Решения durable до сети, capture durable до fill; capture SHA в attempts.
Не более 16 токенов в scope, резерв запросов учитывает один resync.
Пока НЕ подключён к серверным единицам/исходам по расписанию.

117 tests PASS in 2.82s: test_free_metar_stream_paper_v1,
test_stream_confirmed_paper_v1, test_stream_book_confirmation_v1,
test_book_stream_agreement_v1, test_free_metar_paper_v1,
test_free_paper_strategies_v2. Искусственные 12 decisions /18 fills, replay exact;
исходы/ревизия/частичные корзины проверены тестами, не будущая прибыль.

Real public probe 07:42:21.837681–07:42:24.201063 UTC: WSSS 33/29, 3 GET,
1 connection, 2 confirmed books, source ages 46.075/155.061s, RTT .221/.216s.
All worker threads stopped, no leftover threads, full raw replay exact.
outputs/stream_confirmed_paper_v1_2026-09-08/python_probe/; capture SHA
 a8f8735317d75e79a93f639eb3bf911b6ec6b4fbfecbb8b81a1fdf506296f658.
Probe code hashes: transport04b1cddf0da69137a6acd7cc0f89bf4f5f1c9be467db4a75a45f9b33cc7a22c7;
confirmatione223bfc78c6af5402b292fa26609e171c14e81fe2dad3f0eab802a219b19ec05;
fill556ed79524e5fadace9a434bd4493a1334b29ea6227a7a84b456cea9772ef535.
No forecast evaluated or order sent during probe. Historical token IDs rebound to
fresh Gamma active/accepting YES markets; not treated as current signals.

Proof archive outputs/stream_confirmed_paper_v1_2026-09-08/stream-confirmed-paper-proof-v1.tar.gz:
610421B/36 payload files+manifest, SHA a93835c303228e427877b4032034fda55a8766dde4200636e5186b66f15bde9a.
Isolated no-network replay 07:45:12.957568, 12 decisions/18 fills/0 closed,
synthetic identity364f64b53cb9fc8bcc67388312876078f1a88f78454d127a1184f3af77591a0a.
Archive snapshot immutable; this local prerelease isn't deployed. Do not reuse its
synthetic DB after code edits. New change needs new proof and new runtime identity.

Next: fresh server68 orientation/resources/current631 manifests; server Python3.12
isolated wheel check, scoped staging and canary, own scheduled runner plus independent
outcome/closeout updates. Avoid a second outcome HTTP collector when existing raw
outcomes can be reused. Old DBs and all live/risk/orders/TG untouched.
Last actual server read is 06:45 UTC in runtime_before.json, not current now.
No active tool sessions remain. No blockers; don't mark goal complete/blocked.


## Дополнение 2026-09-08 06:18 UTC: пользователь возобновил работу; фундамент и книга

Пользователь остановил работу командой «пауза» и затем явно написал «продолжай».
Новый turn — PROGRESS; goal ACTIVE/прибыль UNPROVEN. Серверные изменения не делались.

Короткая карта: docs/POLYMETEO_FOUNDATION_START_HERE.md. Найдены прежние внешние
проекты в /Users/mac/Projects/iCloudOffload/PolymeteoExternal. Восстановлены72файла;
изSQLite812179markets выделены20439temperaturecontracts,2177events(454безгода).
Все20439исходныхстрокповторносверены;38eventsбезYES1,3pricesне0/1;ниодиннеadmitted.
Документ docs/FOUNDATION_EXTERNAL_RECOVERY_2026-09-08.md. Output
outputs/foundation_external_recovery_2026-09-08/. Основнойстарыйarchiveнеизменен.
Новыйarchivepolymeteo-foundation-external-2026-09-08.tar.gz9255146B/90payloadfiles,
SHA4dc2b03a7ca5ddf5c9a50b3876239cfebbe6192eb1a3bef3cba3b20debc15a0f.
verified06:09:28, bundle_receipt.json. Крупная6.65GBSQLiteвarchiveне включена.

ЗавершенлокальныйreplayдвухWS/RESTprobes04:58и05:00:
docs/BOOK_STREAM_AGREEMENT_2026-09-08.md;
core/book_stream_agreement_v1.py +work/analyze_book_stream_agreement_v1.py,
16testsPASS0.23s. outputs/book_timestamp_probe_2026-09-08/agreement_v1.json.
Из48REST46полностьюсовпалисlatestalreadyreceivedWS,1Seoul27olderstateonly,
1Tokyo27samehash/timestampbutbid0.04size135RESTvs155WS. ПричинаUNKNOWN.
Singapore29run2all4oldtimestamp151.384–187.572sfullymatchednewsubscriptionseed,
last3hadPONGbeforeHTTP. Старыйclockнеобязательноплохаядоставка;hashonlyнедостаточен.
Analyzerexecution_permission=false,никакихизмененийfrozenpaper60spolicy.
Archivebook-stream-agreement-proof-2026-09-08.tar.gz305023B/54payloadfiles,
SHA9a307440bdfe98edffb19a1a8a39bc22f0b6a7614ab204e9c1194d9c8a9e97cd;
isolatedreplay06:25:47byteexact48comparisons. bundle_receipt.json.
direct_raw_checks.json independentlychecksSingapore64asks/no bidsandTokyo135/155
withoutimportingstreamcore. Singaporehad0deltasBEFORElastREST,2AFTER; do not
claimunchangedforentirerun. Frozen CODEhashesinsideagreement_v1.json.
Следомновыйscopedprospectiveexecutionexperiment: freshREST+latestfullWSagreement,
PONG/timeouts/resync,передdeploymentfreshruntimeorientation/resourcecheck.
Последниеserver631hashesнижеисторические04:35–04:43;невыдаватьзасвежие.


## Дополнение 2026-09-08 04:51 UTC: первый финал и нулевой денежный поток

Сначала читать `docs/FIRST_METAR_FINAL_TORONTO_2026-09-08.md`.
В04:40:50.455683UTC получен GammaFINAL Торонто2026-09-07, выиграл25°C.
Outcome signature f30b787ac440a85b8b8460de9d0cd588be38340e37bef76c5593f14141bf7c56;
rawSHA2ff1c78d909fdac2504648d313b2be9f4a826cde9dbacb721e718ef764f9271a.
Одна station-day, 12альтернатив:10UNFILLED/2NO_ENTRY(nativefullmissing).
Все15legscenarios отсеяны book_server_time_stale_or_future; три книги,
HTTP200 свежие, внутреннее время старше receipt на284.740–488.080s.
Это отказ симулятора, не биржи. Все выбранные токены24/26/27 получили payout0,
но покупки не было: денежный поток каждой альтернативы0, НЕ фактический убыток.

Forecast02:17:30(local22h), paperdecision03:17:16, возраст~59m46s.
METAR23samples/max25/current21. Gaussian sigma1.5: P25=.2611173,
P(T<24.5)=.3694413, Brier=.6624224; savedcurrent P25=.49504117,
Brier=.4519381. Новые четыре варианта совпали, т.к. достигнутый max25
доминировал прогноз оставшегося прогрева. Не отбирать источники по одному случаю.
Следующий предметный вопрос — вечерняя форма распределения и отделение
ошибки наблюдённого максимума от ещё возможного прогрева.

Accounting fourth natural04:40:50–04:41:06success, total576decisions/627legs,
queue84,12EVALUATED_FINAL/564PENDING,0originalclosed,0newHTTP.
Это ещё НЕ закрытие исполненной позиции: по первому финалу все потоки0.
Strictreplay576/627/cacheexact, отдельный zero-flowcheck без settlementфункции.
Прежние432decisions/386attempts/36forecasts/432assessment_history byteexact.
631/631/topologyPROVEN04:43:09; PnLsource68PROVEN04:44:08.
DB17690624B SHA6b927f92d116a2a2d44eaf40df082955344572f77d6e1f0b476aa1fa2fc9e0c9.
Детали: `outputs/free_metar_paper_accounting_v1_2026-09-08/fourth_automatic_run/`.

Архив этого каталога `free_metar_first_final_proof_2026-09-08.tar.gz`:
15860279B/30files SHA67d09d5a49d92721d8993f41e4f6a71b57594ab014cf4d45f0cb0dff18efbbe3.
Изолированный повтор04:50:35:576/627/12final и first_final_review точный,
2.718s. Квитанция first_final_archive_receipt.json. Старые архивы не менялись.

Калибровочный архив в `outputs/free_metar_calibration_v1_2026-09-08/`:
`free_metar_calibration_v1_proof_2026-09-08.tar.gz`,1037015B/25files,
SHAf38fa71a76366907b05724be3fb54c754de78b7209126ac445fc3407356849af.
Изолированный replay04:42:51 точный, 0training. Артефакт сохранён04:39:36,
до получения первого финала нашим контуром, и после него не переобучался.
Новые исходы не добавлять задним числом в старый source_snapshot.

GoalACTIVE/UNPROVEN; текущий turn PROGRESS: калибровочная процедура и первый
реальный финал. Не заявлять прибыль, отбор источников или откалиброванные веса.
Следом: свежие финалы/очередь, проверка семантики book timestamp и вечернего
распределения. Калибровка на сервер не установлена; frozen CODE не менялись.

## Дополнение 2026-09-08 04:40 UTC: локальная процедура калибровки

Предыдущий goal-turn — PROGRESS: независимый accounting установлен и два
natural runs проверены. Текущий — PROGRESS: рабочая локальная процедура fit/apply
и строгого повтора; новый серверный deployment не делался. GoalACTIVE/UNPROVEN.

Основной документ `docs/FREE_METAR_CALIBRATION_2026-09-08.md`; файлы
`config/free_metar_calibration_v1.json`, `core/free_metar_calibration_v1.py`,
`work/fit_free_metar_calibration_v1.py`, 24 новых теста. 80 тестов PASS 2.71s.
Рецепт `748377a90dd0c19d8c0fb871200acd7c719e07a9148452d8948cb8e70d79732f`;
результат `2dfdbec1c787987f2ba72fd75010c612156fd2b9e4cf251c6820ebc28304bd9e`.
Полные CODE/хеши — `outputs/free_metar_calibration_v1_2026-09-08/release_identity.json`.

Источник прочитан 04:35:45UTC, отчет04:30:38: 129cases/48station-days/48stations,
1419base probabilities восстановлены, 126declaredNOAA/3WU,0final.
Все129sourceBLOB точно совпали с producer. DB1245184B
SHA9fbc246cf99abbc6f1cf64fab0e26b886e50dc816a2fe17612da6bdba9aea25e.
Источник `.../source_snapshot/`; проверенный результат `.../validated_fit/`.
Ранний `first_fit/` не финальный: его исходный код отдельно сохранён.

Группы: primaryNOAA/WU ×local6h; базаdecayed_current_bias, grid5bias×5sigma.
Equal station-day after hours; train90dates,localdate≤fitUTCdate−2days,
labelreceipt≤fitclock. Min50station-days/14dates/3stations — исследовательский
порог, НЕ доказательство значимости. Actualtrain0,fitgroups0, status
INSUFFICIENT_TRAINING_SUPPORT; apply не принимает необученную группу.
Старые модели/бумажные решения/веса не изменялись. Будущий вызов apply требует
реальной квитанции доступности артефакта до новой записи прогноза.
Обучающие метрики не объявлять out-of-sample. После накопления данных нужна
заморозка артефакта и следующий отдельный тест, затем денежное сравнение.

Accounting третий natural04:30:38–04:30:55success. Total432decisions/386attempts/
577legs/36forecasts, exactsource/original, queue228,0final,0newHTTP.
Strictreplay432/577/cacheexact. DB13660160B
SHA3c928355efa7b3e431cd27f7c776df62eb132ea705ee385c2c3a78fbdf7fad49.
`outputs/free_metar_paper_accounting_v1_2026-09-08/third_automatic_run/`.
631/631 PROVEN04:33:33; manifest hashes повторно подтверждены04:35:45.
На174 несовпадение canonical/code_identity, сообщённое задачей чистки, здесь
имеет статус UNKNOWN: точной старой копии/истории этой пары не подтверждали.

## Координация 2026-09-08: серверная чистка и локальная калибровка

С задачей чистки пересечений по предложенному однофайловому watchdog 174 нет.
Точная сводка, новые реестры 631 и намеренно приостановленные службы:
`docs/SOURCE_CLEANUP_COORDINATION_2026-09-08.md`. Watchdog здесь не устанавливать.
Текущая разработка калибровки локальная; серверные frozen CODE не изменяются.

## Дополнение 2026-09-08 04:19 UTC: независимый регулярный accounting установлен

FOLLOW-UP04:20UTC: второйautomatic04:20:28–04:20:45success,
144newdecisions/126attempts/187legs. Всего288/258attempts/385legs/24forecasts,
all exactoriginal/source. Прежние144decisions/132attempts/12forecasts/
144assessment_history неизменны. Queue384→336приsource528→624.
Все288PENDING_OUTCOME,0final. Strictreplay288/385/cacheexact/0closed.
Wall15.134931s/CPU4.192835s/MemoryPeak123551744B (это фактическийпиквторого).
DB9175040B SHA1dec5fa64f57571bbbb7d099fcbc81e40fd3e4c09acd5f95700dae38bead970b.
631/631/topologyPROVEN04:20:45.665971; `second_automatic_run/`.
Теперьдваautomaticcycles подтверждены; ниже исходныйпервыйсрез.

Второй отдельный архив `free_metar_paper_accounting_v1_second_proof_2026-09-08.tar.gz`
в каталоге этого этапа: 8 168 108 байт, 30 файлов по манифесту,
SHA-256 `b47aa0f104e94896fa6b8115601f9c3aed9907a18f490ea799679986b6b53f89`.
Квитанции `second_archive_receipt.json` и `second_portable_replay_receipt.json`.
Первый архив сохранён отдельно. Последний проверенный серверный срез — 04:20 UTC;
следующий проход и первые исходы нужно читать заново, не предполагать их успех.

Документ `docs/FREE_METAR_PAPER_ACCOUNTING_2026-09-08.md`, подробности
`outputs/free_metar_paper_accounting_v1_2026-09-08/DELIVERY.md`.
На68установлен04:09:42.595644 новый `weather-free-metar-paper-accounting-v1.service`,
OnSuccess `weather-free-metar-outcome-score-v1.service`. Own timerнет;
existingnativeoutcometimer OnUnitInactive10min/OnActive20s активен.
Первыйautomatic04:10:19–04:10:35success, parent04:10:13–04:10:19.
Ручнойcanaryне запускался: guard увиделужесуществующийжурналдоsystemctlstart.
Не перезапускатьслужбу из-затогоошибочногоmanualguardвыхода.

Identity `4da8a9b88468ea11497e89937b9bf669215e7ef64d2be7d34047a3219cec21f7`;
policy `b4643bb5ce49ef8e6b488cd8a0878a3cd1b877c558df877c9cbbb0588da8a94d`;
collector `61e11e5359a388b4df1b4ec6c4603736d72c8ab20c873b5b4879720d9ba35158`;
verifiercore `fa03c81d80ddb3e904eab46d1e092b4d97af35c44f74190c7c85a78a892abd2a`;
scoreboardv2 `fa619f58dd5847d6c347e01549523c3c75ebe0df23872db713fbb34773078b13`;
replayer `b786573d937bd54481484731c3ac040c6fa7ca65970fa113846597864ffbebe1`.
15CODEзаморожены, см.final_code_identity.json. Не менятькодподэтимжурналом.
Старыйpaper269b..., native, hourlyproducer/scorer CODE/политикине менялись.

631/631entriesиscope-topologyPROVEN04:11:57. НОВЫЕserverhashes:
auditor d30bd7e26ea602213c318bca5457016767054849f809743fcae2de52b26091d5,
canonical cb5a02db8cb8302fbba3780990a0db10bd09da9ed47f2dcc1997c6e59a579de3,
identitymanifest179c6c8bbf573b556af3c70d1218958f4a1db14435f24e8673127a79e4e3f8be.
Не использоватьстарые623/617/dirtylocalauditorповерхэтих. Точныебайтывstage/files
поstage/plan.json; before/содержитпредыдущие623. Backup
`/opt/weather-hunt/state/server68/outputs/free_metar_paper_accounting_install_20260908/20260908T040940.769870Z`.

Первыйsnapshot `first_automatic_run/`:144decisions/132attempts/198legscenarios/
12forecasts, всеexactoriginal/sourcecopies. Sourcepaperимел528decisions,
ещё384вqueue. Все144PENDING_OUTCOME;0realclosed/0newHTTP.
DB4755456B SHAa57b6a75573c66ca37221dd4bd6c7923d2e1dfb1a9453ca2faaac37dd98c444a.
Wall14.937816s/CPU4.060501s/MemoryPeak[not set]. Report04:10:35.518175,
captured04:11:57.596464; sourceoutcomereport04:10:19.062756.
PrivateNetwork=yes, AF_UNIXonly, Writeonlyownoutput. LimitCPU25/RAM256/90s,
inner60s,DB512MiB/60000records,192newdecisions/384lifecycle/64newfinals/
32MBnewraw/run. Фактический import ограничился144из-засуммывходов31,149,821B.

Ownoutput `/opt/weather-hunt/state/server68/outputs/free_metar_paper_accounting_v1/`.
Это зеркало+оценкиТОГОЖЕэксперимента, не новыйпортфель. PnLнеприбавлять
кoriginalpaperилиlocalfull-evaluator;12cohortsтожеальтернативные.
Originalpaperclosed/entrycash не переписывает; онсамзакрываетприresumedrun.
Новыйaccountingнезависимотweathertrigger, но нужендоступныйoutcomejournal+
freshreport≤30мин. Error=>ACCOUNTING_UNAVAILABLE безденежнойсводки.

Copied originaltables/rowids/BLOB сsourcecomparisonнакаждомпроходе; newdecisions
replayactualforecast/rawquotes/previousbalances/openpositiongates; newattempts/
closedreplayonce. assessment_history append-only, currentpointer наfingerprint
изисходныхверсий. Sourcefinalrevision/changedforecastудаляетвкладизcurrentPnL.
Finalsсжаты, sourcebytesпроверяются; rawGammaразворачиваетсядлянужногоevent.
Originalforecast/statistics/coreCODEнепереписывалисьдляоптимизации:
отдельныйscoreboardv2 линейноподатамсчитаеттежецифры. Вreport.scoreboard
bundle `free_metar_paper_scoreboard_bundle_v1`, общиедатырядыссылками;
`core.free_metar_paper_scoreboard_v2.unpack_dates` восстанавливаетстаруюschema.

117tests passed3.16s; release localcanary384records imports144/144/96+idle0,
508legs exact, newraw≤32MB,0/0idlenewwork. Localidentity3a73e138... не переносилась.
Earlyprototype24b79кодвprototype_24b79_code/, earlycheckнеfinal.
Synthetic60kclosed/5000contexts:9.332406s,afterserializationmaxRSS90882048B,
report1237561B. ЭтоaggregationonlyMac, неwhole60kserverrunсsourceIO/CPUquota.
Исходныйdate-scanбылостановленCtrlCи заменёнотдельнымкодом; результатыточноравны.

Proofarchive29files/4206432B,
SHAbaf9e99057c9294dd587d5dedd5556ce08502a62c9eede4892b796a7eedaca7a.
Полностьюизолированныйreplay04:17:19внеrepo проверил144/198/cacheexact,
0realcashflows. `portable_replay_receipt.json`. Нельзявыдать0finalпроверок
задоказаннуюдоходность/реальноепервоеcloseout.

Диагностика04:18:17: hourlysourceпоследнийразполучил4GammaHTTP200в04:04:28
дляAtlanta/Miami/NYC/TorontoSep7;11marketsкаждый,0closed/0resolved,
reason gamma_resolution_pending. CDNageдо265s, max-age300. Это ихсостояние
наполучение04:04, непроверенноеутверждениепро04:18. Pending-recheck30min,
поэтому04:10due0приmature4 нормален. Nativeoutcomeимелmature0: полнаяv2
дляэтихстарыхднейотсутствовала;hourlyпроверяетихсамостоятельно.

Далее: следующийnatural(послеlastnative04:10:02/finish04:10:13;проверитьtimer),
очередь/immutablefirstrecords, первыереальныефиналы/парноекачество/PnL,
затемкалибровкаивкладисточников. Рост/whole-runtimecapacityнедоказаны,
неподниматьлимитыбезизмерения. SourceSQLiteROtransactionвimportнаживомDB;
следитьзафактическойконкуренцией/временем, не утверждатьотсутствиелоковнавырост.
Hostfirstsnapshot2CPU/load3.14/4.98/4.35,availableRAM2208MiB/swap221MiB/disk76%.
Live/risk/orders/Telegram/174неизменны. GoalACTIVE/UNPROVEN,turnPROGRESS,
нетgenuineblockers. Полноцельне достигнута,complete/blocked не ставить.

## Дополнение 2026-09-08 03:44 UTC: парное денежное сравнение готово локально

Новый документ `docs/FREE_METAR_PAPER_COMPARISON_2026-09-08.md`;
пакет `outputs/free_metar_paper_evaluation_v1_2026-09-08/DELIVERY.md`.
Из foundation собран отдельный read-only evaluator исходных paperрешений.
Identity4215d79c1e15e333a54b426848b82ddd90006c9447582d7d603704f8bb8ed0c8,
coreSHA9c7ebb49edfb0c38a75b86cb451e0731c259d34586aade0e5e459b3ddb7128cd,
CLISHA9019cef22016e7c4dbe149f90da32793a02378f8db5db49e154945b592436e89.
Файлы `core/free_metar_paper_evaluation_v1.py`, `work/evaluate_free_metar_paper_v1.py`.
Старый frozen paper/source/model CODE НЕ менялся. Никаких серверных установок.
100 предметных тестов passed1.96s, полный actualsnapshot replay11.238556s Mac.

Третий naturalpaper03:26:57–03:27:26 success, captured03:32:16.
Всего144decisions/12contexts/132intents/198legscenarios/96simulatedfills,
51OPEN_PAPER/25PARTIAL_BASKET/56UNFILLED/12NO_ENTRY,0CLOSED.
Добавленные4events KBKF/KDAL/KHOU/KLAX. Savednativefullmissing6/12events
даёт12NO_ENTRY;другие5вариантовдоступны12/12. Это coverage, не skill/profit.
32GET/wall27.699886s/CPU6.781512s/MemoryPeak[not set].
DB4182016B SHA2a66fea2a932728323bddecc5b8baf10547e9ce431370a6fc83924a4e9ca4a04.
Source read03:33:01 сreport03:23:51.848408,DB888832B
SHAbd127f8014ea7f916d3be76596c9186fb25ea40ec927aecba7ec8082bd110388.
Evaluation asof03:33:02. Это сохранённыйсрез, не актуальное состояниепосле.
Все144decisions/198legs строго повторены, прежние96/92attempts/8forecasts
побайтово неизменны. 12forecasts exactsourcecopies. 623/623identity/topologyPROVEN.
Последние auditor/manifestSHA остались из03:17блока ниже, не заменятьстарымлокальным.

30пар:6models×2strategies, exactcontext event/station/day/phase/decisionclock/
forecastcase+prediction/snapshotids/GammaSHA+receipt. Operationalview все записанные
NO_ENTRY с отдельным availability; comparableview обеINTENT/VALID_ABSTENTION,
без отсутствующихмоделей/входов/portfolio constraints. Unfilled0 иpartialloss
сохранены; даже0ждётобщегоfinal. PnLnullпри0evaluated, не нулевая доходность.
Station/phase/primary-family slices exploratory, eventday sums/date totals,
cash/share/lowerfee отдельно. Differenceoflower не гарантируетобаfeescenarios.
Scorerprimaryfamily — источникисхода, а не семействоforecast.

Independent accounting читаетfinalизhourlyscore и revalidatesrawGamma/fullroster/
token/condition/clocks, сquarantinechangedforecast/revisedfinal. Не пишет original
paperclosed/cash. Failedpaperreport допускается через rebuilt integrityview
изlastarchivedsourcestate; полнаяистория выборов/остатков/fills повторяется
старым frozenreplayer передоценкой. Синтетическиaccountingбезпогодыпроверен,
реальныхfinalоввэтомсрезе0. Нельзя утверждатьдоказанноереальноеcloseout/profit.

IMPORTANT: evaluator толькоLOCAL OFFLINE, НЕ новаяservice. Оригинальный
serverpaperпо-прежнемузапускаетсячерезOnSuccessweatherproducer. Поэтому
эксплуатационнаязависимость егоcloseoutотуспехапогодыОСТАЛАСЬ. Исправлена
возможность независимогорасчёта, нерасписание/егоentrybalance.
Локальныйevaluator64MiB/file и3000decisions hardstop, требует standalone
immutableSQLitecopiesбезWAL/SHM/journal, SHAдо/после. Не добавлятьегорастущий
полныйreplayвкаждый10минцикл. Fresh03:33host2CPU/load7.19/4.66/4.19,
availableRAM2400MiB/swap545MiB/disk76%. Нетдоказаннойсвободноймощности.

Proofarchive27manifestfiles/4663306B,
SHA11e0c4e87b9e36bb321e7635133787e661f417ef33024158a5fd5104ce17a43a.
Впакетеexactcode,4inputs,expectedreports,docs,receipts. Isolatedreplay
`portable_replay_receipt.json`: rows byteexact, reportexactкромеpaths/walltime.
Не использоватьранниеprototypechecksкакfinalrelease;ихкодоставленрядом.

Следом: накопительныйнезависимый closeout/evaluation с новым журналом,
проверкой только новых decisions/attempts иsource revisions, ресурснымилимитами
иnaturalrunproof. Затемпервые реальныеfinals/paired quality+PnL, вкладисточников.
До04:00UTCпервыеlocaldaysнеоканчиваются;это не гарантируетвремениfinalGamma.
Live/risk/orders/Telegram/174 неизменны. GoalACTIVE/UNPROVEN,turnPROGRESS,
нет genuine blockers. Не ставитьcompleteпоэтомуотчёту.

## Дополнение 2026-09-08 03:17 UTC: METAR-кандидат проверяет бумажные сделки

Follow-up03:24UTC: второйnatural03:22:22–03:22:53success добавил48решений
EHAM/EPWA/FACT/KAUS. Всего96decisions/8events/138legs/76simulatedfills,
45OPEN_PAPER/11PARTIAL_BASKET/36UNFILLED/4NO_ENTRY,0CLOSED. Все96/138
строго воспроизведены; первые48decisions/46attempts/4forecasts неизменны,
все8forecastcopies точноравныsource. ВторойDB2846720B SHA
d4158ba9960335df924a3bb1061fa6d0ac0aab53c24b518665ff89d85d3b9c17.
36GET/260193B/wall26,21801s/CPU6,671916s/MemoryPeak[not set],623/623PROVEN.
`outputs/free_metar_paper_v1_2026-09-08/second_natural_run/`. Ниже первыйrun.
Первыйproofarchive27files/1422798B SHA7b35150165ca38c01262bd26f239f819d0014fa31287586f9908c1f7a6f1e6c0
проверен отдельно отрепозитория, replay48/69 exact. Не заменять этотснимок вторым.

Следующее звено работает: `docs/FREE_METAR_PAPER_V1_2026-09-08.md`.
На68 установлен `weather-free-metar-paper-v1.service` в03:13:12 UTC;
OnSuccess после `weather-free-metar-intraday-v1.service`, своего timer нет.
Запись только `/opt/weather-hunt/state/server68/outputs/free_metar_paper_v1/`.
Первый natural03:17:11–03:17:41 success. Epoch03:17:12.949210, decision03:17:16.001327.
48решений CYYZ/EDDM/EFHK/EGLC,46intents/2missing-full-native NO_ENTRY;
69leg scenarios/53simulated fills,35OPEN_PAPER/1PARTIAL_BASKET/10UNFILLED,
0CLOSED.16отказов поtimestamp4уникальных tokens.12альтернативных портфелей:
4hourlyварианта+saved_native_full/saved_current_model ×Exact YES/adjacent basket.
Не складывать их PnL/не считать все сценарии независимыми сделками.

Все48decisions/69fills строго воспроизведены наMac изserverDB;4forecastBLOB
побайтово совпали с read-only source outcome journal.36GET/261384B,
wall26,31385s,CPU6,788577s,MemoryPeak[not set] — не выдавать256МиБ за расход.
DB1478656B SHA1c37b7a55305c0751e235187d65871c7188949bfe73b271b18821efe270d3865.
623/623актуальный реестр и точечнаяtopology PROVEN. Хост2CPU,load4,44;
это не общая исправность/свободная мощность сервера.

Identity `269bcbda3273c9671a68e1b297b7420c8af282dc19e00bbd599f6fa39eec0fd1`.
Core `613f2874cfb96230def8a46799497192ddce429ac123bab014352242c6175786`;
runner `62964085e3a29bcffd05b3255b4b60970633779b1311647bb514ade6f386e4fb`;
policy `1d4c0393b6109bf59c5eb6356c4782ec9d0342a4cf76f9d9719652d0e7ab9e6a`;
replayer `02347073aac6c60b109d1f42dd4fd4958fa10c36ffa462df76bd70c7228c2b87`.
CODE frozen; менять рецепт только с новым журналом.90предметных тестов.
Latest runtime auditor `61786624798cad493d2244ceae6442747270c2041e67f6d430e2c78d0e46d847`;
canonical `1b9c14a760b674de39e5a3b9a28a5d81cd7d98cde580475ac5eee57209d98df1`;
identity manifest `4de8556b2df784967b9c11f4d9fd8fce00837e05ea359a60c7a23838ce5f4247`.
Старые617/611реестры ниже не копировать поверх новых. Backup
`/opt/weather-hunt/state/server68/outputs/free_metar_paper_install_20260908/20260908T031309.772984Z`.

Котировки из exact native-linked atomic passport: unavailable native содержит
contracts=[], это не отсутствие торговых токенов. Frozen hourly source читается
из outcome DB38538..., возрастотчёта≤30мин/forecastage≤1ч; исходный clone точный,
baseline clocks сохранены. До4events/run, firstevent6hphase, onlysame-localday.
Sharedquotes≤180s;durable intents then2slatency +public info/book≤90s,
booktimestamp≤60s,50%depth,1tickslippage,5USD/attempt,1000initial/200reservecap.
Нет новых реальных risk settings. Две fee conventions остаются симуляцией.

Decisions/attempts/closed append-only, crashintent neverretried; revision or
missing sourcecase quarantines PnL and freezes new entries, filled cashreserved.
Квитанции final изhourlyscore revalidated, первые реальные finals ещё не пришли.
Закрытие не требует свежей погоды внутри runner, НО запуск всей службы зависит
от успеха hourly producer: при отказе родителя closeout ждёт следующего запуска.
Проверить этот эксплуатационный предел отдельно, не утверждать полную независимость.
Outcome source recheck72h, затем архив; не обещать бессрочное отслеживание revisions.

CPU25/RAM256МиБ/service90s/transport75s,64GET/32MB,DB512MiB/60000hardstop.
Не сохраняет новые большие native/passport при отсутствии новых решений.
Synthetic60k decode+portfolios5,648s/203685888B RSSMac/DB331595776B;
это не весь runtimeс источниками/HTTP/CPUquota. Суточный рост ещё не измерен.
Два localcanary сохранены отдельно: ранний0c628... до storagefix и финальный
269b...; обе локальные базы не переносились на68 и не слагаются сserverPnL.
Материалы `outputs/free_metar_paper_v1_2026-09-08/DELIVERY.md`.

Следом: новые серверные фазы/закрытия, парное сравнение качества и чистого
результата на одинаковых случаях; калибровка и вклад источников ещёUNPROVEN.
Предыдущий и этот goal turn — PROGRESS. Цель ACTIVE, не complete/blocked.
Native/paper-v2 originalcode/policies/positions, live/risk/orders/Telegram/174
не менялись; новый observer обслуживает только свой альтернативный эксперимент.

## Дополнение 2026-09-08 02:49 UTC: почасовой учёт исходов работает

Кандидат METAR теперь имеет отдельный исходный/оценочный журнал:
`docs/FREE_METAR_OUTCOME_SCORING_2026-09-08.md`.
Установлен 02:42:45 UTC; `weather-native-outcome-score-v1.service` запускает
через OnSuccess `weather-free-metar-outcome-score-v1.service`. Свой timer
отсутствует, используется существующий 10-минутный таймер native outcome.
Пишет только `/opt/weather-hunt/state/server68/outputs/free_metar_outcome_score_v1/`.
Оригинальные hourly/native прогнозы, paper-v2, риск/заявки/Telegram/174 не менялись.

Первый natural 02:43:13–02:43:19 UTC, статус OK, отчёт 02:43:18.939799 UTC:
47 неизменных копий / 46 station-days / 517 contracts, у VILK часы 7 и 8.
47 pending, 0 финальных событий, 0 scored, 0 HTTP, 0 quarantine. Все дни ещё
продолжались; первые CYYZ/KATL/KLGA/KMIA заканчиваются 04:00 UTC, не путать
с временем публикации финального исхода. Копии 47/47 побайтово совпали с
источником при чтении 02:49:10. Исходные raw weather остаются в hourly DB.
DB 520192 B SHA c89781c6f44fd84f2044d55b970082161606aa765646289a93644af8364fc53d.
Wall4,61786s / CPU1,266936s; MemoryPeak [not set], не подменять лимитом256MiB.
Source snapshot:46/49 событий; HKO собственной обсерватории нет, SAEZ/SBGR
после последней будущей часовой точки. Нет очереди старых правил в этом срезе.

Identity `38538ffba9cd155006c3af8b23278e29e8c2a1ee4b0948b49e6d53cdb03adb30`.
Core SHA `2d31c26d30ec552c4803ca70c05959e9e91c89c11a447f79046ba761dc0d355a`;
runner `5b08356d200b35f4eed20faa2601ce6b46fc643e4ea087d90f61b649d58f7ca8`;
policy `67a13794e53467a591de0b14480a384490ef22f35902700d33b6ecdb248e0de6`.
CODE frozen, новую версию не писать в этот журнал. 62 предметных теста.
Локальный строгий replay копий/код/политика/пустая сводка совпал, но 0 реальных
scored — НЕ доказательство первого принятого финала/точности/доходности.

4 исходных варианта + только полные сохранённые baseline; multiclass Brier,
log loss/RPS, парные сравнения на точно общей выборке с равным весом дней.
Копии исходных BLOB неизменны; изменение/исчезновение случая или конфликт
исхода исключает его. Raw Gamma из native outcome переиспользуются readonly
с исходными часами; до4 новых GET, pending30min, final daily72h then archive.
CPU25%, RAM256MiB, 75s/inner60s, DB256MiB/60k hard stop. Synthetic aggregator
60k2,29s/133054464B maxRSS на Mac — не полный серверный запуск.

617/617 актуальных записей и точечная topology PROVEN. НОВЫЕ server hashes:
auditor `b66927f8e503ac9fa7fd5330bb84c8198192db0889881d3dfc5a44d604679074`,
canonical `7999cc491d1376ff8e2ad519b1f8537e4403e40f6c3cd8d173188106dab8545e`,
identity manifest `7560282d013a0046e78edacf52ae964fc4f33d286127cda7a15e8944b4525d7b`.
Не перезаписывать их старыми локальными/611-entry версиями из нижней истории.
Backup `/opt/weather-hunt/state/server68/outputs/free_metar_outcome_install_20260908/20260908T024242.889318Z`.
Доказательства: `outputs/free_metar_outcome_score_v1_2026-09-08/DELIVERY.md`.
Следом: исполнение именно METAR-кандидата на новых стаканах и первые реальные
финалы, далее парное качество и вклад источников. HKO/последний час требуют
отдельной версии, а не ретроспективной правки. Цель прибыли ACTIVE/UNPROVEN;
эта работа — PROGRESS, оснований complete/blocked нет.

## Дополнение 2026-09-08 02:21 UTC: почасовой бесплатный METAR-кандидат

Фундамент собран: `docs/POLYMETEO_FOUNDATION_2026-09-08.md`. На его основе
построен прямой GFS/ICON + AWC METAR кандидат, четыре фиксированных варианта,
без WU как обязательного признака и без старых обученных коэффициентов.
Model identity `03c6e3d258674fd70dc659d1010cfd1a9c4b462ce63edfd71739cbb436fd8850`.
Локальный первоначальный срез: 48 station-days, 32 без полной суточной native,
2 112 вероятностей, код и точные входы сохранены. HKO требует собственной
обсерватории; ZSJN/ZHCC исключены. σ и source gap не обучены; прибыль UNPROVEN.

С 02:15:22 UTC установлен `weather-free-metar-intraday-v1.service`, без timer,
OnSuccess после `weather-native-intraday-inputs-v1.service`. Пишет только
`/opt/weather-hunt/state/server68/outputs/free_metar_intraday_v1/`.
Первый прогноз на событие/местный час неизменен; пропуски можно дозаполнять.
CPU15%, RAM256MiB, service90s/inner70s, DB1GiB hard stop, 60k cases cap.
Не увеличивать лимиты вместо измерения роста. Raw gzip + content dedup.
Collector identity `7ea531fde04a21edf757071748d75c15d4aa040305dabae7474dd18bba86107d`;
runner SHA `3a9e225aa3fe24a3f3b3a2722d945bd6cde69edcd52cfcce4fb174d8df7ec260`;
policy SHA `a8fb346711ed9d025e06f8ffd18218ea4fd7a888323fa6a35003c99589f2fdaf`.
47 тестов. Нельзя менять зависимости и писать под прежней identity.

Первый natural 02:17:17–39 UTC: 5 cases, 1 без полной native, 55 contracts /
220 probabilities. 3 METAR GET / 121759 bytes, 4 Gamma GET / 217108 bytes.
19,0579s wall, 2,733097s CPU, measured MemoryPeak98959360 B, DB1298432 B.
43 pending по старым правилам; HKO отдельно. В02:19:25 одноразово добавлены
27 ранее полученных локальных Gamma-ответов с исходными часами (без новых GET).
Второй natural02:21:48–02:22:23 добавил31case,20безnativefull. Всего36SD,
396contracts/1584probabilities,21безnativefull,35NOAA/1WU. Все36 строго
воспроизведены на сервере02:23:55; первые5 case BLOB неизменны. 16METAR/4Gamma,
wall32,2722s,CPU4,733036s, DB2928640B SHA
40182c492bc3d9d8d16f05f1a6f43394430fc100d6d888a5a6ae25398ca34c84.
MemoryPeak второго запуска [not set], не приписывать ему пик первого.
12аэропортов ещё в очереди свежих правил, HKO отдельно. Нельзя заявлять48
серверных случаев по локальномуcanary. Кеш по правилам≤1ч, max4newGamma/run:
полное покрытие часовых фаз пока не доказано. Следить за дозаполнением.

Все5 строго воспроизведены на Linux/Python3.12. На macOS/Python3.14 есть76
различий только вычисленных вероятностей, максимум1,11e-16; другие поля
совпадают. Не объявлять межплатформенный replay побайтовым, не округлять и
не перезаписывать оригиналы ради проверки. `work/replay_free_metar_intraday_v1.py`
намеренно строгий. Детали: `docs/FREE_METAR_HOURLY_COLLECTION_2026-09-08.md`;
пакет `outputs/free_metar_hourly_v1_2026-09-08/`.

611/611 актуальных записей PROVEN. Server auditor SHA
`374262fbba22cb2a24201bdaa2bc19855604b7a7d4bbc7aeeb9573a0a0dc1352`,
canonical SHA `ed66ba70ff39a7839719462bd5dba15e9fe6dab4f43080bc7d734badd4306750`,
identity manifest SHA `979d2168e30cf0d0451e69195dfa9d9ac8c19aea0b88ee95aba573a8115189c7`.
Не подменять серверные реестры/аудитор старой локальной версией.
Исходы и исполнение именно METAR-кандидата ещё не присоединены.
Работающий paper-v2 сохраняет отдельные прежние альтернативные портфели.
Реальные заявки, риск, Telegram и сервер174 не менялись.

Также уже закрыт описанный ниже старый дефект native outcome reader:
с 01:29 UTC работает отдельный `weather-native-outcome-score-v1.service` с
10-минутным таймером; исходные native cases не изменены. См.
`docs/NATIVE_OUTCOME_SCORE_V1_2026-09-08.md`. Его journal identity
`35dab4965d91d3c7c9da4e24c456c2cce45e52d10536e3103a43613dae22af8c`.
Нижние записи об «ещё не исправлено» относятся к предыдущему времени.
Цель прибыли активна; шаг PROGRESS, оснований объявлять complete/blocked нет.

## Дополнение 2026-09-08 01:04 UTC: native intraday input collector запущен

Приоритетный follow-up01:08UTC: **v2 probability-score outcome reader нечитает
реальныйформаткеша**. Прямойвызов server `work.run_free_market_model_v2.outcomes`
на`outputs/pair_market_settlement_cache.json`:2008entries/0nested.event/
0acceptedtokenlabels/errors={}. Cache12 025 550bytesSHA
5ee13e1516ea9c7049ddf5345ac65daa03dd8faed9d9570cbb3ae8f5d3373a03;
runnerSHA91b61dd1456daa48a454c394c39c73e78b6e5501b1fc0305dfc52a5289f996d9.
Reader ожидаетcached.event.markets, cacheхранитtoken_settlements. Современные
форматыдополнительноevent_token_ids/market_token_ids/winning_yes_markets.
Точнаяквитанция и3полныхобразца:
`outputs/intraday_native_data_v1_2026-09-08/native_settlement_cache_reader_audit.json`.
Это НЕдоказанныйдефектpaper-v2closeout (унеёсвойpublicGammafetch), иНЕноль
реальныхитогов. Следомсделатьстрогийверсионированныйoutcome/scoreoverlay:
event/condition/tokenиclocks, rawGammaпроверкаприкритичнойнеполнотекеша;
неизменятьfrozen nativeproduceridentity/егоначатыезаписи. Это ещёнеисправлено.

Работает `weather-native-intraday-inputs-v1.service` на68 после paper-v2
через новый OnSuccess drop-in85. Собственного timer нет. Код/политика
существующих model/paper-v2 не изменены. Epoch00:56:48.171561UTC,
identity b6ffd9939d7949163cf829151b3c3d82948fa33207f97c39352f09e4680627ee.
Output `/opt/weather-hunt/state/server68/outputs/native_intraday_inputs_v1/`.
CoreSHA3afa4a3e8375d9df19c8ee5b7ce0324d7c8d3eccf5b74e30f77abeeb6a75733b;
runnerSHA5f1acf6300b94519a83dc3678f9295352f5074a7ccc08009149461e0ba31e806;
policySHAb2bf5d565e287f8f535aa5a59c1f40d59bfb553381177f7000faf6cba3a73532.
Любая смена этих зависимостей требует нового журнала, старые cases не менять.

В00:42UTC 33/49today-событий native недоступны по full-day/hourly_anchor_missing,
хотя все49 имеют хотя бы одну полную оставшуюся сетку. Новый collector различает
full-localday и remaining-grid, пишет13-подобные obs/40поля старой схемы безNWP
старого продукта плюс per-model remaining forecast features. Никаких новых
предсказаний/вероятностей/ордеров. WU-proxy не hard floor NOAA. Inputs raw+SHA,
source rules доcutoff, максимум4GammaGET, 8 000 004bytesbody, CPU25%,RAM256MiB,
service60s/inner45s, DB256MiB hard stop, без автоматического удаления.

Установлено00:56:02UTC, 595/595реестр. Первый natural00:56:46–59:31cases,
18безnativefull; второй01:01:50–02:01:+26cases,18безnativefull. Всего57/35SD,
36безnativefull,57сremaininggrid;53NOAA/2HKO/2WU. Все57пересчитаны изraw,
первые31caseBLOB неизменны. DB2 834 432bytesSHA
69e6ce56ca80bcf820958606a15bdc2113acdb0c60a92b832a12df288f2d8269.
65тестов +10тестов будущегоdescription-adapter. CPU2,800455s/2,631061s,
wall10,9013s/9,6199s, MemoryPeak=[not set] — не подменять лимитом/нулём.
Узкая topology PROVEN observer, одинwritepath; kernel24hOOMнепересчитывался.

11events в metadataочереди. Ещё3 REJECTED: LLBG/LTFM/UUWW, resolutionSource=null,
но NOAA primary URL прямо вdescription; WU толькоfallback. Подготовлен
`core/weather_primary_rule_v3.py`, SHA bf267a5fb76a06fbd7c6357c7ec0cf4b2f36e569d500b4706a61eacd2b24248d.
Он **только локален**,не подключён.34/34архивныхответа приняты против31/34v2;
старые31rolesсовпали. Exact station airport/date/C/sourceparagraph/soleURL и
market-description checks; scope новыхdescriptions толькоэти3станции.
Следом внедрить это вверсионированном collector, сохранитьv1cases/inputs;
потом separate outcome overlay и forecast-informed intraday distribution.
Коллектор v1 самlabelsнепишет, outcome_join=NOT_IMPLEMENTED.
Объём зацелыесутки ещёнеизмерен; не обещать что256МиБ хватитнамесяц.

18UTCполная forecastpair наконецPROVENна68: paired00:35:29.789UTC,
pairIDb0e3290f06ec36a1ff1c2aaa767f3c3e4b2a2931db11d9b7ce6d959afc27a97f,
envelopeSHAaab19d6eed0414c9c5999bafcb50a0e40e7545de3e7f7526164c36078b5e7cb9.
Точный native00:41:29.924176 ссылаетсянаэтотхеш. Документацияобновлена.
Квитанции/до-срез/инсталлятор/2DB/replay:
`outputs/intraday_native_data_v1_2026-09-08/`.
Документ `docs/NATIVE_INTRADAY_INPUT_COLLECTION_2026-09-08.md`.
Freshserver auditorSHAfe26653edb07000dff2bd4bb8e1bb3cf244bfeb92ff04b5ee187bc74001c9183,
canonicalmanifestSHA843866fc072c019324149d2add0f065e1dab93c6e8b7de90363caf90363c809f,
identitymanifestSHA40bc66eb3e6cfd61b6827a268ad23bc7aad596114090fad0be821027ac9b3029.
Не заменять серверныйаудиторстаройлокальнойверсией. Live/risk/orders/Telegram
и174не менялись. Последний PnLсрез00:41всёещё0закрытых; прибыльUNPROVEN.
Этотgoalturn PROGRESS, неblocked и неcomplete.

## Дополнение 2026-09-08 00:36 UTC: локальная диагностика аналогов — НЕ ПРОДВИГАТЬ

Новый `intraday_source_analog_v1` построен, проверен, но не установлен. На 500
старых случаях / 176 station-days MAE1,334655°C против сохранённой модели
0,970483°C; 18–24h MAE0,122648°C против observed-max0,060150°C. Аналоги без METAR
или кратких трендов почти не отличаются. Не выдавать это за основание удалить
источник целиком. Смесь50/50 с native free пока без проверки качества.

Обучение6 765строк: NOAA1 636/271SD/10дат, WU5 129/890SD/29дат. 22отрицательных
NOAA−WU residuals сохранены. WU для NOAA — proxy, не нижняя граница. Старое
утверждение о224 «физически невозможных» прогнозах ниже WU исправлено:
oldtrain WU6258/NOAA281, oldholdout WU39/NOAA1209. Старые метрики/веса/наборы
не переписаны. Все старые даты уже просмотрены: fresh_holdout=false.

Актуальная модель: `outputs/intraday_source_analog_v1_2026-09-08/frozen_model_reviewed/`,
SHA dd3bd5bdbc6dee1a00f3dba8437016403aebb343e0a19618371c948de9e03ae7.
Core SHA63f3c4e62b82a90058b31154581c0c997f5cc98dd188c806f4bcc17a167b54d6.
Код/политика пока только локальны, runtime не изменён. 54теста; полная пересборка
fit, 1 500прогнозов, 60 000соседей, 42группы метрик проверены.
Актуальный отчёт `development_diagnostic_2`: исправлена погрешность квантиля
на атоме нижней границы, влияющая на coverage, не на mean/MAE. Первый отчёт и
код сохранены, не использовать старую coverage85,6534%; актуальная85,9375%.
Результат `verification_reviewed.json`, документ
`docs/INTRADAY_SOURCE_ANALOG_REVIEW_2026-09-08.md`.
Переносимый архив `polymeteo-intraday-diagnostic-2026-09-08.tar.gz` в той же
папке:14 655 217байт, SHA2f3cda97728060bced540f27c975b1515e0364d6c5875159a8cdd759185c4423.
В отдельной копии проверены57файлов, пересобрана модель, воспроизведены все1 500
вариантов. Временная копия удалена; архив и квитанция
`portable_isolated_verification.json` сохранены. Общая точка входа:
`outputs/profit_causal_dataset_v1_2026-09-08/DELIVERY.md`.

Локальный exact-native/observation/Gamma адаптер: `core/intraday_source_analog_snapshot_v1.py`.
00:17UTC bundle:12смесей/1prior-only/62unavailable из75входящих событий,
ещё5внеfeaturewindow. 60нетGamma в прочитанном кеше,2unmappedprimary.
Это offline replay с первоначальным draft-artifact, не запись прогноза до исхода.
Исследовать native full-localday requirement при обновлении цикла и отсутствие
Gamma для текущего дня безnativeprior. Никакой такой ремонт/новый collector
ещё не выполнен. Следом — новые парные примеры и forecast-informed remaining
trajectory, обязательные baselines native/current/observed-max. До использования
новых отложенных исходов зафиксировать рецепт и критерии принятия.
Цель прибыли активна; этот шаг PROGRESS, не blocked и не complete.

## Дополнение 2026-09-08: бумажная v2, исходный журнал v1 заморожен

Текущий entry-контур на68 — `weather-free-paper-strategies-v2.service`,
OnSuccess неизменённого бесплатного `weather-free-market-model-v2.service`.
Установлено23:55:38UTC,588/588записей реестра PROVEN. Identity
`510a9b3a4786f39b9ec5ed82dd88bbd1b10755ceb9d5f585d5f4527ad3a7064c`,
epoch23:56:45.844587UTC. Исправлены общий HTTP-бюджет на обрывах и параллельных
чтениях, HKO primary URL в тексте Daily Extract, поддержка всех конечных
интервалов и полная проверка лестницы. Timestamp60с и два сценария комиссии
сохранены; их реальная исполнимость/списание пока не доказаны.

Оригинальный v1 отключён от entry-цепочки, 64случая/25открытых позиций сохранены.
Его DB SHA `a71b8d3ce93a7f44e09a08dfc392c094022f89887a92c03d22c17327110fc94f`.
`outputs/free_paper_strategies_v2/legacy_v1_closeouts.sqlite` хранит только новые
сведения об исходах старых позиций. Старый latest заморожен: смотреть legacy_v1
в новом latest. Оригинал доступен новой службе только для чтения; любой дрейф
origin/старого кода блокирует продолжение. Не переносить старые решения в новый
entry-журнал и не перезапускать v1 одновременно с v2.

Первый штатный запуск23:56:43–23:57:07UTC:16решений/24ноги/22симуляции,
2частичные корзины,0закрытых. Все результаты воспроизведены;122целевых теста.
CPU3,210073с, пик47,9МБ,259783байта публичных ответов, резерв0.
Старый код/политика/база сохранены; первые16/32case BLOB совпали.
Второй запуск00:02:25–41UTC: всего32решения/48ног/44симуляции,28полных открытых,
3частичные корзины,1неисполнение,0закрытых. Все48результатов повторены из65входов;
первые16case BLOB и весь v1 совпали. Новые4HKO-решения распознаны правильно,
free-v2 Exact отказан/корзина частичная по timestamp; две старые стратегии полные.
Новая DB SHA `be7981cb96b984e20521e0f0509bfc0d3988653564e330b61c6bb2abcc999dcf`.
Второй поздний systemd MemoryPeak737280байт не использовать как достоверный пик
Python после завершения cgroup; надёжнее первый наблюдавшийся47,9МБ.
Документ: `docs/FREE_PAPER_STRATEGIES_V2_REPAIR_2026-09-08.md`;
квитанции/инсталлятор/узкий откат `outputs/free_paper_v2_install_2026-09-08/`.
Аудитор на сервере новее локального: сохранён и узко дополнен, не затирать.
На предварительном снимке23:54UTC уже был failed
`weather-remaining-gain-forward-evaluator-shadow-v1.service` (также старые
диагностические units, намеренно приостановленная physics и executor-state-pull).
Это не результат установки v2; здоровье всего runtime не заявлено.
Следом: допустимые внутридневные вероятности для native free ядра, новые парные
примеры, критерии экономической проверки до использования закрытых исходов,
сжатие повторных NO_ENTRY и полных пакетов. 18UTC полная пара ECMWF ещё не
подтверждена; ближайший ранее проверенный aligned retry00:35UTC.
Live, реальные заявки, действующий риск, Telegram и сервер174 не менялись.
Цель прибыли активна, реальной прибыли и новых закрытых бумажных исходов нет.
Итоговая квитанция этого шага: `outputs/free_paper_v2_install_2026-09-08/final_receipt.json`.

## Дополнение 2026-09-08: четыре регулярных бумажных портфеля

На68 установлен `weather-free-paper-strategies-v1.service`, OnSuccess
`weather-free-market-model-v2.service`, без собственного таймера. Журнал:
`/opt/weather-hunt/state/server68/outputs/free_paper_strategies_v1/`.
Идентичность `83ea0ea876ac356687c3ed2f00a33b3f225d5cd4974abe06629be3ed415c6acc`,
epoch23:36:31.391307UTC. Первый естественный запуск23:36:30–36:16решений,
24ноги,21симуляция исполнения,3частичные корзины,0закрытых исходов.
Источник прогноза — неизменённая прямая v2 и старые вероятности из того же
паспорта; исторический внутридневной кандидат0,76°C сюда не переносился.
77тестов;34сырьевых объекта и24результата воспроизведены;582/582реестр.
Не складывать портфели и не называть их PnL реальной прибылью.

Открытые технические задачи следующего шага: общий HTTP-счётчик не резервирует
байты до чтения и не учитывает все ветки ошибок; усилить жёсткий бюджет без
потери начатого журнала. Исследовать timestamp неизменной книги (3отказа),
доказать валюту списания комиссии; пока два сценария и худший результат.
Exact сейчас ограничен конечными интервалами в один нативный градус; расширить
на поддерживаемые конечные диапазоны явно и версионировать эксперимент.
При изменении core/runner/policy текущая база откажет по identity: сохранять
старые решения и их будущий closeout, не обнулять/переписывать показатели.
Документ: `docs/FREE_PAPER_STRATEGIES_V1_2026-09-08.md`.
Квитанции/узкий rollback: `outputs/free_paper_strategies_install_2026-09-08/`.
На сервере аудитору применён патч к его свежей версии, а не старый локальный
файл. Он сохраняет проверки рекурсивного диспетчера и новых пилотов.
Live/реальные заявки/действующий риск/Telegram не менялись. Цель прибыли активна.
Второй штатный запуск 23:41:31–36 UTC: всего 32 случая, 28 намерений,
42 ноги, 33 расчётных исполнения, 25 открытых бумажных позиций (из них пять
частичных корзин), три полных неисполнения, четыре NO_ENTRY, ноль закрытых
исходов. NO_ENTRY относятся к HKO: адаптер не распознал основной источник.
Первые 16 случаев побайтно сохранены; все 42 результата повторены из 59 входных
объектов. База 1,17 МБ. Итог:
`outputs/free_paper_strategies_install_2026-09-08/final_receipt.json`.

## Дополнение 2026-09-08: причинный набор и первый кандидат

Фундамент собран; теперь есть локальные 13 502 случая / 49 станций / 40 признаков,
254 точных архивных поколения и проверка воспроизводимости. Исправленный формат
HKO даёт 10 518 исследовательских примеров. Старый эксперимент заморожен отдельно:
1 248 случаев / 32 станции / пять дат, MAE 0,7595°C против сырого 1,3701 и старого
калиброванного 0,9835. Это старые IFS/AIFS, не новая прямая v2; США/HKO отсутствуют
в итоговом сравнении. В 224 случаях среднее кандидата ниже текущего максимума.
Не продвигать в торговлю или выдавать за готовые вероятности. Следующая версия
нуждается в допустимом распределении remaining gain и новых парных данных.
Исходный holdout уже просмотрен, HKO-fix не сопровождался переобучением/пересчётом.
27 тестов прошли; полная повторная сборка совпала по хешу, все 1 248 прогнозов повторены.
Подробности: `docs/CAUSAL_WEATHER_DATASET_AND_INTRADAY_BASELINE_2026-09-08.md`.
Артефакты: `outputs/profit_causal_dataset_v1_2026-09-08/`; цель прибыли активна.
Этот этап локальный, серверы/торговля/риск/Telegram не менялись.
Переносимый архив181,1МБ проверен из отдельной распакованной копии:572файла по
хешам, все1248прогнозов совпали. Копия проверки удалена. Точка выдачи двух архивов:
`outputs/profit_causal_dataset_v1_2026-09-08/DELIVERY.md`; подробная квитанция
`portable_bundle_verification.json` в том же каталоге. SHA архива
`606ed18d9ba11e78e079061ab6c428bb5441e676890aca1c139256b0e871b38a`.
Следующий естественный перенос полного цикла ECMWF18UTC ещё не наблюдался;
предыдущая проверенная пара12UTC остаётся действующей в пределах24часов.
Не путать нерешённый переход пары с намеренно остановленной дополнительной физикой.

## Дополнение 2026-09-08: целая пара бесплатных прогнозов

Текущее регулярное сравнение v2 на68 пишет в
`/opt/weather-hunt/state/server68/outputs/free_market_model_v2_pair_v1/`.
Старый `free_market_model_v2/` сохранён как предыдущая версия, его ошибочный
health от22:41UTC не является здоровьем новой службы. Исправлен разрыв сроков
между GFS/ICON18UTC и ECMWF12UTC: теперь v2 читает один проверяемый пакет.
Подробности и ограничения: `docs/FREE_FORECAST_ATOMIC_PAIR_REPAIR_2026-09-08.md`.
Фундамент: `docs/POLYMETEO_FOUNDATION_2026-09-08.md`; цель прибыли активна,
новые стратегии ещё не завершены. Причинный набор — см. дополнение выше.

## Дополнение 2026-09-07: очистка слоя источников

Убрана ошибочная PWS-привязка LLBG к турецкой IISTAN64; валидатор проверяет идентичность, координаты и свежесть. На сервере 68 намеренно приостановлены пять служб дополнительной физики и её входов через центральную research-queue. Не возвращать их отдельными таймерами как «починку». Причины, архивирование PNG, границы проверки ансамблей и восстановление: `docs/SOURCE_LAYER_SIMPLIFICATION_2026-09-07.md`. Приостановка Цзинаня/Чжэнчжоу сохраняется. Live, риск, ордера и Telegram не менялись.

## Дополнение 2026-08-03: единая бумажная бухгалтерия v1

Winner-only Telegram headline reconciled against frozen Polymarket
settlements and replaced by a canonical read-only master. Fresh server-68
truth: 482 Telegram signals, 456 executable entries, 434 closed, 36 wins / 398
losses, `-$1,585.250378`, with 22 executable entries still open/unpriced. The
full master currently has 830 versioned positions, 708 closed, 79 wins / 629
losses; cross-version PnL is explicitly non-additive. The clean-evidence layer
is 49 wins / 473 losses and `-$1,589.756086`.

Canonical files, proof policy, and canary acceptance are recorded in
`docs/PROJECT_PAPER_ACCOUNTING_V1_2026-08-03.md`. The isolated accounting
timer is enabled on server 68. Server 174 was compatibility-tested only from
`/tmp`. Live, Telegram, risk, orders, and the frozen v11 formula were not
changed. Full local verification: 4,507 passed, 21 skipped, 178 subtests
passed.

## Дополнение 2026-08-03: отдельная post-peak upper-NO v11

После провала v10 собрана новая, изолированная бумажная гипотеза. Она не
наследует денежный выбор v10: официальный максимум и время относительно пика
сначала выбирают +1 NO, затем синхронный стакан только проверяет исполнение.
Добавлены `core/post_peak_upper_no_v11.py`, отдельные builder/accountant/replay,
тесты и неустановленные systemd units. Все неполные случаи сохраняются как
наблюдения. Подробный контракт и границы приёмки находятся в
`docs/POST_PEAK_UPPER_NO_V11_IMPLEMENTATION_2026-08-03.md`. Live, Telegram,
risk и orders не менялись; прибыльность v11 ещё не доказана.

Canary установлен на сервере 68 отдельными таймерами. После трёх наблюдений:
3 поколения, 1 738 сохранённых строк на последнем снимке, 0 готовых денежных
кандидатов, 0 позиций и 0 несовпадений версии. На сервере 174 выполнена только
компиляция из `/tmp`; установленный исполнитель не менялся. Полный локальный
набор: 4 495 passed, 21 skipped, 178 subtests passed.

Дата проверки: 2026-07-29, часовой пояс оператора — Europe/Kiev.

## Источники правды

- канонический код на Mac: `/Users/mac/Projects/polymeteo`;
- рабочий погодный и бумажный сервер 68: `68.183.9.4:/opt/weather-hunt/new-chat`;
- сервер исполнителя 174: `174.138.0.113:/opt/polymeteo_executor`;
- неизменяемые контуры: live, Telegram, risk и orders.

По умолчанию разрешены только чтение, наблюдение, shadow и paper. Реальные
сделки не включены.

## Текущая архитектура

1. Основной погодный и рыночный контур: наблюдения, рынки, стаканы и бумажные
   решения.
2. Региональные и модельные сравнения: независимая проверка прогнозов.
3. WeatherBuck 2: вероятности текущей, +1 и +2 температурных корзин с реальными
   ask, bid, глубиной, спредом и расходами.
4. Погодная физика: прогрев, облачность, радиация, дождь, ветер, бриз,
   влажность, высотная атмосфера и другие наблюдаемые явления.
5. Авиационно-синоптическое обогащение: физическое объяснение продолжения или
   остановки прогрева. Пока не командует реальными действиями.
6. Слой времени: городские окна максимума, время погодного события, бумажного
   входа и первого движения рынка.

## Что подтверждено в этой проверке

- исполнитель снят с 68-го сервера и безопасно работает на 174-м;
- флаги реальных сделок и уведомлений исполнителя выключены;
- состояние исполнителя передаётся на 68-й через проверяемые поколения файлов;
- серверный код 68-го зафиксирован отдельным коммитом `02795643`;
- 162 серверных теста прошли;
- обычные журналы получили ротацию, исследовательские журналы не обрезаются;
- 1.62 ГБ старых расчётных журналов перенесены в проверяемый архив;
- LTAC отделён как необязательная отдельная модель: отсутствие её свежего
  файла не означает отказ обычных наблюдений Анкары.
- полный локальный прогон: 4 292 теста прошли, 21 ожидаемо пропущен,
  178 дополнительных проверок прошли;
- из 74 записей рабочих деревьев удалены только 3 недействительные записи;
  ни один существующий каталог не удалён.

## Честный текущий результат WeatherBuck 2

На 2026-07-29 основная бумажная механика выбора третьей, более горячей корзины
имеет 6 официальных закрытий, 0 побед и `-$6.25` после расходов. Это не отказ
сервера: все 6 входов имеют сохранённый стакан. На тех же случаях:

- первая по погодному рангу корзина: `-$1.49`;
- соседняя вторая корзина: `-$0.03`;
- скорректированная соседняя корзина: `-$0.02`;
- удержание выбранной третьей корзины: `-$6.25`;
- выход при достижении `+25%`: `-$2.31`;
- выход при достижении `+75%`: `-$3.72`.

На всех уже реализованных, включая ещё не закрытые официально случаи,
вариант `+75%` пока показывает `+$0.12`, но без крупнейшего победителя
остаётся `-$2.66`. Поэтому это ещё не доказанная прибыль. Новые фильтры не
добавлялись: все наблюдения сохраняются, а механики сравниваются параллельно.

## Что ещё требует новых результатов

- минимум 20 новых независимых официально закрытых бумажных случаев;
- сравнение вариантов выхода на одних и тех же входах;
- отдельный отчёт WeatherBuck 2 после расходов, без крупнейшего победителя;
- постепенное наполнение паспортов городов и временных окон.

## Безопасный порядок следующей задачи

Перед любым изменением модели обязательно применяется
[правило развития модели](MODEL_CHANGE_PROTOCOL.md): скриншот сначала становится
учебным случаем, затем новая гипотеза проверяется параллельно на всём наборе.
Одиночный удачный или неудачный график не является причиной менять правила.

1. Проверить состояния серверов 68 и 174, таймеры и свежесть источников.
2. Проверить отсутствие включённых реальных сделок.
3. Читать только новые уникальные бумажные случаи, не смешивая их со старой
   статистикой.
4. Показывать для каждого входа погоду, корзину, ask/bid, глубину, расходы и
   варианты выхода.
5. Не менять live, Telegram, risk и orders без прямого разрешения пользователя.

## Дополнение 2026-08-01: временной паспорт и 18 replay-кейсов

- Погодный сборщик теперь восстанавливает точный `observation_utc` из группы
  METAR `DDHHMMZ`, а также сохраняет offset-aware местное время снимка,
  местное время наблюдения и часовой пояс станции. Торговые пороги и решения
  не менялись.
- На production-снимке сервера 68 все 462 строки текущего локального дня
  получили местное время. Точный UTC наблюдения есть у 374; остальные 88
  относятся к четырём станциям без погодного источника (`source=null`,
  `fresh=false`) и намеренно остаются `null`.
- Архивный replay теперь охватывает следующий UTC-файл, необходимый для
  вечера американского локального дня, и связывает официальный исход только
  через resolved token settlement после построения ценовой траектории.
- Повторный рыночный прогон покрывает 18/18 контрольных город/дат: 103 888
  наблюдений, 387 реальных токенов, 387 исполнимых серий. Официальный исход
  связан для 17/18; Гонконг за 31 июля остаётся `open_or_unconfirmed`.
- Подробный отчёт: `docs/SCREENSHOT_18_REPLAY_REPORT_2026-08-01.md`.
- Полный локальный прогон: `4415 passed`, `21 skipped`, `178 subtests passed`.
- v9 на сервере 68: 25 входов, 23 открыты, 1 официально закрыт, 1 закрыт
  provisional-заменой; доказательные ворота `1/20` и `1/3`, integrity `PASS`.
- Safety подтверждён: `paper_only=true`, `shadow_only=true`, orders/Telegram/
  live/risk изменений нет.
- Сервер 174 в 06:22 UTC был штатно перезапущен во время `apt-daily-upgrade`
  (systemd re-exec), а не этим ремонтом. Все три наблюдательные службы активны;
  Telegram watcher выключен.

Ограничение: старые changed-only журналы не позволяют задним числом доказать
одновременный полный стакан current/NO/+1/+2 на каждом историческом timestamp.
Рыночные траектории 18 случаев доказаны, но недостающие неизменившиеся книги
не синтезируются. Полный единый расчёт доказывается проспективно на новых
атомарных снимках; уже замороженные паспорта v9 не переписываются.

## Дополнение 2026-08-01 10:30 Europe/Kiev: атомарный паспорт стаканов

- Сборщик переведён на `temperature_ladder_books_v2`. Каждый полный снимок
  получает один `capture_generation_id`; тот же идентификатор записан во все
  строки стаканов и в погодные факты. Полный `latest.json`, `state.json` и
  `status.json` публикуются атомарной заменой.
- Каждая строка явно хранит хеш сборщика доказательств, bid/ask, обе глубины,
  спред, верхние уровни, исполнимость `$1` и статус применения комиссии
  версионированным paper-контрактом. Пустой стакан или отсутствующий источник
  остаются наблюдением `unavailable/source_missing`; новых фильтров нет.
- Для US официальный AWC/NWS/Synoptic fallback теперь переносит точный UTC и
  местное время наблюдения, источник и часовой пояс. Значения `fresh` и
  `date_aligned`, которыми пользуется замороженная v9, намеренно не менялись.
- Добавлен отдельный read-only verifier и автоматический health timer. Он
  проверяет схему, свежесть, единое поколение, хеш сборщика, четыре роли
  `current YES/current NO/+1/+2`, bid/ask, глубину, спред, исполнение и safety.
  Недоступная рыночная роль сохраняется как предупреждение, а не торговый
  запрет.
- Финальный server-68 canary прошёл два изолированных поколения:
  `1738/1738` и `1738/1738` успешных книг, ошибок 0, два разных generation id,
  итог `PASS`. Пик памяти 72.9 МБ, CPU ограничен 15%; production до PASS не
  менялся.
- После развёртывания production-циклы прошли: общий `1738/1738`, US
  `308/308`, ошибок 0. Автоматический health — `PASS`, failed units — 0.
  Хеш сборщика на Mac и server 68:
  `553d7c88ac527a499584b342e1301f6ee586564c86c13e1959e6c8f21759907c`.
- Хеши замороженной v9 не изменились: adapter
  `e392f5d11abdfa3cda47f557b3a7170910de1791e52e67d939e9ef0b8b9c000d`,
  contract
  `4af42063a27b9e84e1d2dc9c9e374264b499942d3953fedfdbe3eb7a250a51b8`.
  Выбор, замена, комиссии и пороги v9 не менялись.
- Аудит честно разделяет эпохи: все нынешние 26 замороженных паспортов —
  `pre_atomic_capture_passport`; они не переписаны. Новые входы будущих дат
  будут автоматически попадать в `post_atomic_capture_passport`.
- Текущие доказательные ворота v9: `2/20` официальных закрытий и `1/3`
  независимых дней; статус reconciliation —
  `COLLECTING_MORE_OFFICIAL_CLOSES`, integrity `PASS`.
- Повторный архивный контроль 18 случаев остаётся `18/18` по рынку и `17/18`
  по официальному settlement. Hong Kong 31 июля всё ещё
  `open_or_unconfirmed`; автоматический settlement refresh активен.
- Финальная локальная проверка: `4423 passed`, `21 skipped`,
  `178 subtests passed`; после последней диагностической правки — ещё 37
  целевых тестов. `py_compile` и `git diff --check` чистые.
- Server 174 не изменялся: три наблюдательные службы active/running,
  `NRestarts=0`, кэш `status=ok`, 47 городов, 1738 quote rows, данные свежие.
- Live, Telegram, risk и orders не менялись; во всех новых снимках и проверках
  `paper_only=true`, `live_enabled=false`, `orders_sent=false`,
  `telegram_sent=false`, `risk_changed=false`.

## Дополнение 2026-08-12 19:37 Europe/Kiev: приоритет exact-settlement receipt

- Причина малого покрытия локализована: WU-сборщик корректно запускается до
  ladder, но намеренно ограничен восемью запросами на цикл при 46 текущих
  station-day. До ремонта приоритет получали только четыре почти готовых
  `CONFIRMED_FACT_LAG_YES`; перспективный post-peak кандидат мог ждать общей
  ротации и получить exact-settlement receipt слишком поздно.
- Добавлен bounded prewarm для `POST_PEAK_UPPER_NO`: только в
  `EXPECTED_PEAK_WINDOW`, только при исполнимом входе, ожидаемом after-cost
  результате не меньше `$0.05` на paper `$1` и только если остаются разрешённые
  prewarm-причины. Отрицательные, неисполняемые и уже физически пробитые
  NO-корзины не получают приоритет. Лимит запросов `8`, формулы и разрешения на
  деньги не менялись.
- На точном предремонтном server68 fixture приоритет расширился `4 -> 5`:
  `EGLC`, `EHAM`, `EPWA`, `LIMC` плюс `SAEZ`. Overflow остался `0`, три слота
  общей ротации сохранены.
- Две естественные генерации 16:30 и 16:35 UTC прошли без ошибок: `8/8`
  fetch, priority `5/5`, `decision_relevant_coverage_status=PROVEN`. SAEZ в
  обеих atomic-генерациях получил точный receipt той же генерации с возрастом
  `0.167` минуты; после пересчёта у него остался только честный blocker
  `post_peak_cooling_not_confirmed`.
- Связанный suite: `266 passed`; runtime identity server68 `163/163 PROVEN`,
  manifest `server68-wu-settlement-candidate-priority-v1-20260812`. WU цикл
  занял около 10 секунд и 1.64 CPU-секунды; серверный лимит и расписание не
  расширялись.
- Текущий source-authority overall всё ещё может быть `BROKEN/NO_EVIDENCE` для
  других неперспективных или конфликтных городов. Этот статус не скрыт и не
  ослаблен: ремонт гарантирует своевременное доказательство выбранным
  перспективным кандидатам, а не делает все 46 рынков доказанными одновременно.
- Safety: `paper_only=true`, `shadow_only=true`, decision influence/orders/
  Telegram/live/risk остаются `false`.

## 2026-09-07 18:10 UTC — source value Stage 2

User authorized source usefulness/API/physics assessment and reversible removal.
Full report: `docs/SOURCE_VALUE_STAGE2_REVIEW_2026-09-07.md`; source registry and
proofs: `outputs/source_value_stage2_2026-09-07/`. 2,509 truth station-days;
legacy/GFS/ICON comparison; separate HRRR remaining-day comparison; 1,020 exact
physics replays. No prediction weights, live, risk, orders or Telegram changed.

- 174 EGLC ILONDO288 removed from approved PWS roster after August 31 −10 C
  disagreement and September 1–6 missing data / September 7 HTTP 204. No approved
  PWS => clear cached values, mode disabled, no network attempts. Collector active.
  Main SHA256 `52929656ebb185e2cecedef469f2418232e9d67769ad093acb69b5bf00d36089`.
- 174 `weather-storm-context-shadow.timer` and 68
  `weather-storm-context-pull.timer` disabled/inactive. Working but expensive
  radar/lightning context changed zero fields in 1,020 exact decision replays.
  Data preserved; do not restore merely because the timers are disabled.
- 68 bounded verified journal reader installed with import-only patch to the
  actual deployed physics script, plus manifest entries. 1,731 real rows/cursors
  exactly match; isolated 80 MiB canary passed. Core probabilities unchanged.
  Canonical physics service remains paused/previous failed status retained.
  567/567 runtime identity entries PROVEN after install.
- Prior source simplification, seven-day PNG retention and ZSJN/ZHCC exclusion
  preserved. GFS/ICON, IFS/AIFS, HRRR/NBM and ensemble shadows retained because
  removal is not justified; HGEFS is a local GEFS+AIGEFS union, not a third input.
- CRITICAL OPEN ITEM: Synoptic direct WRH access returns HTTP 403 (account access
  settings). Actual `weather-noaa-wrh-moscow` snapshot unavailable/zero rows even
  though its process exits 0. User asked how important WRH is: fresh current book
  contracts show 78/80 tracked events (47 stations) declare WRH as primary; other
  two events HKO and RCSS/WU. This is high priority, not a source to retire.
  Toronto rules allow WU only under provider-data-unavailable-by-next-day-23:59-ET
  condition. Our credential 403 is not that condition. Do not automatically
  substitute WU/METAR. User was asked asynchronously about restoring legitimate
  Synoptic account access; no key should be pasted in chat.
- CheckWX v1/v2 and Open-Meteo historical-forecast fallback actually work. The
  candidate api.weather.gov EGLC endpoint returned an empty feature list and is
  not a substitute for exact WRH. Old per-source failure ledger ends May 10;
  do not invent current per-API uptime from aggregate cycle success.

## 2026-09-07 18:20 UTC — user excludes all paid APIs

User explicitly rejects Synoptic pricing and, in follow-up, ALL paid APIs.
Do not keep asking for a Synoptic subscription/key. New direction and bounded
probe results: `docs/FREE_SOURCE_CORE_DIRECTION_2026-09-07.md`.
AWC returned usable temperatures for 48/48 active airports; IEM 47/48 for
16:00–18:00 UTC (RCSS missing). HKO remains a separate official source. IEM is
archive/gap recovery, not an independently measured temperature or guaranteed
fastest channel. NWS KBKF lagged AWC one hour in the single current probe.
Proposed backbone: direct ECMWF IFS/AIFS, direct NOAA GFS, DWD ICON, regional
HRRR/NBM; preserve measured models while validating direct-vs-seamless extraction.
Open-Meteo hosted free tier is non-commercial and has no uptime guarantee; do
not promise it as permanently free commercial backbone. Direct source processing
cost must be measured on our servers. No runtime mutation in this discussion.
WRH market rules remain external authority; METAR/IEM cannot silently become
exact WRH truth. Exact free all-station WRH replacement remains unproven.


## 2026-09-07 19:40 UTC — first free-core block deployed, shadow only

User authorized first implementation block and server changes. ALL paid APIs
remain excluded from the new design; no subscription/key requests.
Report: `docs/FREE_CORE_BLOCK1_IMPLEMENTATION_2026-09-07.md`.

- 174 compute root `/srv/weather-compute/app`: direct GFS, ICON, ICON-EU collector
  installed with resource bounds and the existing shared model lock. New timer
  `weather-compute-free-forecast-v1.timer` enabled at 04/10/16/22:10 UTC; 48h horizon.
  Existing forecasts/collector/trading runtime were not switched to these inputs.
- 49 active stations, ZSJN/ZHCC excluded. All 48 airport coordinates in the new
  plan aligned with AWC stationinfo, HKO remains its separate observation point.
  Largest inherited coordinate differences: LTAC 22.02 km, EFHK 13.40 km,
  LEMD 12.40 km. Legacy IFS/AIFS coordinate plans remain unchanged; account for
  this difference during product comparisons. Scope changes isolate cache/history.
- Final full run 19:32:17 UTC: 147/147 fields, zero errors, 245419314 download
  bytes, 64.872 CPU seconds, 214.1 MiB peak. Raw GRIB not retained. Four cycle/scope
  caches and 30-day history bounded within the new output directory only.
- 68 existing compute bridge extended for one new output; accepted 899290 bytes
  SHA256 1b3f77e0a84a47af4bf2f9c0a35a02d9af1a4fd1d0faf53f8dd85c4d9870dc59.
  Runtime identity after install PROVEN 567/567; local/deployed new files match.
- Simple causal IFS/AIFS station candidate implemented and frozen. Retrospective
  evaluation DOES NOT improve on prior audit station-bias reference: MAE deltas
  +0.0171/+0.0103/+0.0075 C (00/06/12h), all confidence intervals cross zero.
  Candidate explicitly NOT PROMOTED. Raw-model improvement is NOT a gain over
  current POLYMETEO. Previous audit reference is not full atomic model replay.
- Server candidate snapshot has 179 variants with exact source exports embedded;
  local replay matches all 179 and input hashes. Proof scope is candidate only.
  New GFS/ICON have no prospective outcome proof or trading weights yet.
- Validation: 13 targeted tests, 40 runner, 256 money/weather passed.
  Evidence: `outputs/free_core_block1_2026-09-07/`, including final host receipts,
  `deployment_identity_proof.json`, `baseline_replay_proof.json`, evaluation.
- Backups: 174 `/srv/weather-compute/operator_backups/free-core-block1-20260907T1915Z`;
  68 `/opt/weather-hunt/state/server68/outputs/free_core_block1_20260907/backup`.
  Stop only new timer for rollback; restore narrowly with subsequent-change checks.
- Earlier PWS/storm/research-job reductions and 662.6 MiB satellite archival saving
  preserved. This block performs no broad cleanup. Old Synoptic WRH timer has NOT
  been dismantled; WU access rights and exact free WRH replacement still unresolved.
- Next: prospective source comparison with truthful timing/coordinates/coverage,
  observation integration and calibrated market probabilities before promotion.
  Full source migration is not complete. Live, risk, orders and Telegram unchanged.

## 2026-09-07 19:53 UTC — prospective source scorer installed; empty WRH poll paused

- User asked to fix the remaining source-measurement/WRH gap. Implemented and
  deployed `work/score_free_sources_forward_v1.py` on 68, standalone stdlib, no
  network or model fitting. New hourly :55 UTC service/timer with output-only
  filesystem access, 25% CPU/256 MiB/180s limits. 174 compute untouched this turn.
- Epoch 2026-09-07T19:51:39.721194+00:00 immutable in
  `outputs/free_source_forward_v1/evidence.sqlite`. Initial 342 normalized rows
  (IFS115/AIFS115/direct112), 0 scored cases, future final truth pending. Strict
  first-seen cutoff, 00/06/12 local, partial days excluded, provider families
  separate and conflicting values quarantined. Includes paired prespecified
  IFS+AIFS plus one direct source comparisons; no auto weights/promotion.
- Legacy retrospective truth loader's pre-Sep7 boundary left intact. New scorer
  supports future dates. Provider-final score is NOT market settlement proof;
  explicit coordinate/sampling differences remain. Hourly exported-input health
  is NOT measured per-API uptime. Rolling 60 days, SQLite page limit65536.
- 9 focused tests, runner40, money/weather256 passed. 571/571 runtime identity
  hashes verified after four new files. No changes to live/risk/orders/Telegram.
- IMPORTANT WRH host clarification: `weather-noaa-wrh-moscow.timer` is on68,
  not174 (174 unit absent). Last actual snapshot19:50:09 unavailable/0observations,
  settlement_permissionfalse. Disabled timer19:52:58 under user's no-paid policy.
  Snapshot preserved, no substitutions. Restore only if justified by access:
  `systemctl enable --now weather-noaa-wrh-moscow.timer`.
- Public WRH browser London City table works without our API key (139 rows);
  automated free all-station server path remains unproven. Do not equate missing
  account entitlement with provider outage or convert rounded F into exact C.
- Evidence/report: `docs/FREE_SOURCE_FORWARD_MEASUREMENT_2026-09-07.md`,
  `outputs/free_source_forward_2026-09-07/server68_final_receipt.json`.
  Backup on68: `/opt/weather-hunt/state/server68/outputs/free_source_forward_install_20260907T1955Z`.

- Follow-up proof19:55UTC: natural hourly service run succeeded, immutable epoch
  preserved, two healthy checks per forecast group. Public WRH metric settings
  fixed via Advanced Options -> Metric -> Apply Settings (`units=metric` URL).
  EGLC rendered138rows, Temp C; UUWW rendered140rows, Temp C. Sep7 preliminary
  visible maxima25C EGLC /13C UUWW; NOT finalized market truth. Two-station public
  browser access proven; unattended server extraction still unproven.

## 2026-09-07 20:23 UTC — same-cycle/same-coordinate/common-6h comparison deployed

- User authorized doing available next steps now. Added direct IFS/AIFS2t to
  independent aligned comparison, no production weights or old IFS plans changed.
  New `work/capture_aligned_free_forecasts_v1.py` on174 reuses27cached GFS/ICON/ICON-EU
  fields and fetches18ECMWF fields for0..48h every6h. Exact Range with public AWS
  fallback; identical cycle, requested station coordinates and sample timestamps.
- Real canary completed20:19:56UTC:45/45fields,0errors,11,556,642downloadbytes,
  36requests,8.809CPU-s,77.3MiB peak. Output3e198b703f10b268528bd1222cca67c2de2d45360bab7deefad9bffc41671162
  confirmed on68. Native grids still differ; no elevation correction.
- Added two sequential ExecStartPost stages to existing174free-forecast unit
  (bounded shared lock, aligned collector, aligned publisher). Existing4/day timer
  retained. Canary/publish/pull proven; full updated timer chain next run pending.
- 68 bridge accepts `free_forecast_aligned`; scorer partitions cohorts and rejects
  unequal cycles/sample times in aligned paired comparisons. Existing epoch and
  342rows preserved;288aligned rows added,0scored cases (future truth pending).
  571/571 code identity verified.25focused+40runner+256money tests passed.
- Sampling audit actual same fields: hourly minus6h Tmax GFSmean0.6605C/max3.2988,
  ICONmean0.6813/max2.9124; NOT error against truth. Preserve hourly product.
- WRH official obs.js explicitly queries Synoptic with website token. No token
  extracted/reused, no unattended server collector installed. Public browser
  viewing2stations is proven; authorized free unattended exactWRH still unproven.
  User no-paid requirement and paused emptyWRH timer remain; no substitution.
- Report `docs/FREE_SOURCE_ALIGNMENT_2026-09-07.md`; evidence
  `outputs/free_source_alignment_2026-09-07/`. Backups174
  `/srv/weather-compute/operator_backups/free-alignment-20260907T2025Z`,68
  `/opt/weather-hunt/state/server68/outputs/free_alignment_install_20260907T2025Z`.
  Live/risk/orders/Telegram untouched. Legacy IFS worker exact hash unchanged.

- Follow-up full-chain proof: updated174service completed successfully on cached
  cycle, aligned0requests/0bytes;68pull+scorer succeeded, new outputSHA ed1496c76dedd0308f1443a0ec950a3f045bcaf7fbdb8bcb6bab1ac768e74ef9.
  `full_chain_174.json`/`full_chain_68.json` capture this later generation.
  The earlier raw aligned artifact/receipts remain first-canary evidence.

## 2026-09-08 Kyiv / Sep7 21:28 UTC — free market model v2 built locally

- User requested a ready new model. Built an isolated stdlib probability model
  from direct GFS/ICON/ICON-EU and aligned IFS/AIFS. Equal weights per provider
  family, fixed 1.5C component sigma, experimental hourly-minus-6h adjustment;
  none are calibrated/learned improvements. Five frozen variants compare family
  removals and sampling adjustment, by station and decision-time cohort.
- 112 tests passed. Input archive replay is identical; first-seen case bytes
  survive reruns. Offline 49 events/1,078 contracts, 31 missing full forecast days.
  Fixed native Fahrenheit mixed-precision boundary gaps affecting 11 US events;
  original quotes retained. 66-case registry valid, NOT a 66-case model replay.
- Separate local prospective epoch 2026-09-07T21:28:08.463819+00:00: 49 stations
  for Sep8, 1,078 records, zero resolved outcomes. Quotes too old for every depth
  scenario; zero claimed fills. No automatic scheduler or server install.
- New model ignores intraday observations; cannot replace cooling-response or
  exact WRH evidence. Existing legacy probabilities are comparison-only. Paused
  ZSJN/ZHCC excluded. No new WU/paid API requests.
- Server68 orientation passed, but pre-existing topology registry showed five
  service entrypoint hash mismatches and two unregistered entrypoints; canonical
  registry also mismatched its code identity manifest. Installation stopped
  under safe-vps-operator identity requirement. Investigate provenance before
  refreshing registration; do not blindly bless hashes. No server mutations,
  live/risk/orders/Telegram changes on either host in this turn.
- Current build report `docs/FREE_MARKET_MODEL_V2_2026-09-08.md`. Evidence root
  `outputs/free_market_model_v2_build_2026-09-08/`: `release_verified/` offline,
  `standalone/outputs/free_market_model_v2/` prospective, proof/receipts and full
  portable tar.gz. Standalone input files are frozen snapshots, not live feeds.
- Next integration: repair proven registry discrepancies, then one bounded
  post-passport shadow trigger, one canary and natural-run proof. Future closed
  labels, uncertainty calibration, actual fee/execution evidence and full rule
  text are still required before promotion. Do not say the model is profitable.

## 2026-09-08 Kyiv / Sep7 21:48 UTC — registry repaired, v2 regular comparison installed

- User authorized resolving the registry discrepancy and connecting regular v2
  comparison. All provenance established against preserved scope, source,
  archive, queue-pause and physics-reader installation receipts. Nine common
  registry rows diverged; 13 known files reconciled, no collector code replaced.
- Exact old canonical manifest found in `/opt/weather-hunt/backups/20260907T2055Z_rotation_ordering_v1/config/runtime_canonical_entrypoints_manifest.json`.
  Its only semantic difference from current was the known research-queue Python
  hash; code identity already had that new hash, but its canonical-file hash
  remained old. Fixed ordering/reference, not blind hash refresh.
- Audit role added for free-source forward and v2; new chained oneshot included
  even when inactive. Patched the fresh server audit (which has extensions not
  present in local tree); preserve them in future deployments. Exact candidate
  passed40 tests, local audit/identity/model68.
- Installed `weather-free-market-model-v2.service` on68. Trigger is appended via
  `weather-atomic-probability-passport.service.d/70-free-market-model-v2.conf`;
  both prior OnSuccess targets preserved. No new timer (90 remain). Private
  network, output-only writes, CPU25%, RAM256MiB, timeout90s. 174 untouched.
- New server epoch21:43:45.196904UTC; no local DB copied. Identity98abb898da0d96412b1b995f835cd03ba565fee39138854ba6b35a95a5808f8e
  matches frozen local model. 49 events/1,078 cases, zero finalized scored cases.
  Canary ~8s elapsed/~2.09CPU-s; actual peak memory unavailable from systemd.
- NATURAL TRIGGER PROVEN: parent finished21:46:34UTC, child ran21:46:34–43UTC,
  matching new generation bb3185c2-f92c-429b-af26-c6185431370d. First-case digest
  and epoch unchanged, new_cases0. Latest scenarios920full/14partial/144unavailable,
  NOT profitable signals, actual fills or proven order admissibility; actual0.
  First-case ledger still retains first-run quotes, not later execution scenarios.
- Fresh identity576/576 PROVEN. Topology92/92 audited services PROVEN,102matching
  entrypoint checks,0mismatch/0unregistered,63/63supervisor entries,0monitoralarms.
  Historical failed diagnostic units outside this census not reset or erased.
- Evidence `outputs/free_market_v2_install_2026-09-08/`, final_receipt.json and
  natural_chain_proof.json. Report `docs/FREE_MARKET_MODEL_V2_DEPLOYMENT_2026-09-08.md`.
  Backups on68 `/opt/weather-hunt/state/server68/outputs/free_market_v2_install_20260908/`
  registry_repair_20260907T214156.040850Z and model_install_20260907T214322.378427Z.
  Prepared rollback_model_stage.py requires hashes unchanged, detaches only v2,
  preserves evidence and prior registry repair. Never overwrite later manifests.
- Regular probability/source comparison now runs. No trained quality advantage
  or PnL established; await later final outcomes. Live/risk/orders/Telegram unchanged.

## 2026-09-08 Kyiv — profit goal and four-month foundation consolidation

- User explicitly set an active goal: build a profitable system, with net costs,
  causal inputs and execution evidence; no paid APIs. Goal is NOT complete.
  Latest steering: collect all accumulated data/variables before implementing
  another strategy from scratch. No new v2 strategy unit was deployed this turn.
- Entry point `docs/POLYMETEO_FOUNDATION_2026-09-08.md`; goal/protocol in
  `docs/PROFIT_MODEL_GOAL_2026-09-08.md`. Evidence and portable bundle under
  `outputs/foundation_inventory_2026-09-08/`. Read this before new model work.
- Read-only inventory: eight physical roots,103,285located file/link records,
  63.764GB logical sizes WITH copies/archives, NOT unique training data. No file
  caps reached. 2,284commits/126available refs from Apr13;3,281path-content source
  versions. Static symbol index52,539names; curated dictionary496records/437names.
- 68 has377Python modules absent locally (243non-test+134test),92different common
  modules,204extra docs.679source/doc versions recovered into isolated archive,
  plus43contracts and2manifest receipts.174 unique source/docs579recovered across
  active release,compute,executor. All downloaded hash receipts verified.
  Do NOT overwrite local/runtime trees wholesale with any recovered snapshot.
- 174 active release actually `/opt/polymeteo_releases/20260903_early_capture_cadence_v1`
  via `.../current`; legacy executor root remains data/process owner.68 release
  `/opt/weather-hunt/releases/20260907T1445Z_paper_stream_v1`.Service inventories
  are configuration/last-result snapshots, not a new full runtime-health proof.
- LTAC declared141checkpoint/58rolling features; complete CSV count849targets,
 847rows each four checkpoint tables,4,215rolling rows Apr16,2023–Aug24,2025.
  Data coverage counted; causal fitness and historical metrics not rerun.
- Recovered Transition FULL21/SIMPLIFIED7 coefficient+Platt models,3,134training
  rows/452station-days per metadata,503frozen history profiles/45stations.
  Both economic_eligible=false/forward-unvalidated. Historical ablation favours
  timing/forecast groups but original /private/tmp labelled/context files absent;
  historical numerical results are REPORT-ONLY until reconstruction/replay.
- Remaining Gain calibration161rows: all trend=missing,158source=conflicted;
  final labels17stop/16exact-next/128overshoot. Preserve target/code, audit/retrain
  data before using weights. P(next reached) is NOT P(final exact token wins).
- Control case union96IDs (local66,server95,shared records match),preserves versions.
  Two external project links dangling;3localJSON parse failures recorded. Large
  binary archives indexed but not expanded; no checkpoint deserialization.
- Next: causal training-row assembler using recovered clocks/targets and clean
  existing journals; compare v2 and intraday candidates; then isolated Exact/Basket
  execution ledger. Account for real market fee/minimum semantics and later books,
  basket partial exposure. Do not reuse early same-snapshot scenarios as fills.
- No server mutations, new API fetches, live/risk/orders/Telegram changes in this
  collection. ZSJN/ZHCC remain excluded; archived records do not re-enable them.

## 2026-09-08 Kyiv / Sep7 22:47 UTC — whole forecast pair, new v2 evidence epoch

- During causal dataset preparation, v2 failed because standalone direct18Z had
  already synced while aligned ECMWF remained12Z. Worker18Z attempt returned
  404 from both ECMWF/AWS for IFS and AIFS. Keep `oper`: scda retiredMay13,2026.
- Implemented `core/free_forecast_pair_v1.py`, original-byte/hash/age/cycle/scope
  validation. Partial collector attempts now go to attempt.json; only complete
  products replace latest+pair. Both404-only missing-product paths may retain an
  existing valid≤24h pair;403/timeouts/budget failures stay errors. Actual field
  receipt clocks preserved. Identical paired input skips collection entirely.
- 174 separate hourly :35 aligned service, CPU25%,RAM256M,720s, shared model.lock,
 80requests/100MB/600s inner budgets. Removed aligned ExecStartPost stages from
  direct forecast unit. Existing direct timer unchanged. No extra timer on68.
- Publisher/bridge support aligned+pair. Fixed staging basename collision:
  both latest.json files must retain relative directories. Installed matching
  publisher and pair core on both hosts; bridge+runner only68, collector only174.
- Bootstrap12Z from verified cached fields22:43:39UTC:45fields,0network,0.383s,
  peakRSS39452KiB. New18Z standalone remains separate. Retry22:44 made4HTTP404
  requests/0bytes, retained pair; source service success,1.030CPU-s.
- Pair id66af94f3174e1fb43cafd4d84dbb4f928c9e2f00c3a1f77209d132a715712373,
  envelopeSHA303292c1808067e59fa958633609063cf2ea71bb14003d98ce0c00ce39680158.
  Verified two-file delivery22:44:25 and natural sync22:46:27 successful.
- First NATURAL new model run: parent22:46:12–25; child22:46:25–36.
  Newepoch22:46:27.903293UTC, identity971dadfdc6535d71dc009f9ccde473fac31628ba887b6585dfcd733e3c2e95a5.
 49event forecasts/1078first contract cases,all1078pending,30events unavailable.
 2.526CPU-s,actualpeaknotretained. Everycase haspairreceipt; rawpair/inputbytes
  archived. Math/policy unchanged. Old1518caseDBSHA837e9be0bfd48839565a01b06c4d144e5d2bd78a90d589e9167d7b4ccb5850d8 unchanged.
- Codeidentity577/577PROVEN;102entrypoints+63supervisorchecks match,90timers.
  Globaltopology91/92PROVEN: legacyaviation-physicsSIGTERM16:12 from deliberate
  sourcepause remains BROKEN. Do NOT restart it or hide its status. Read source
  simplification doc and queue/scope contract before any physics change.
- Evidence and hash-pinned deployment/rollback plans:
  `outputs/free_forecast_pair_install_2026-09-08/`. 70relevanttestspassed.
  Backups68.../outputs/free_forecast_pair_install_20260908/20260907T224223.134934Z;
 174/srv/weather-compute/backups/free_forecast_pair_v1/20260907T224248.218737Z.
- Next complete forecast-cycle turnover still needs natural proof; do not claim
  it from synthetic tests. Current fullpaircycle12Z; hourlyretry at23:35UTC next.
  No live/risk/orders/Telegram changes; no paid APIs; pausedcities remain excluded.
- Next useful goal work: causal row assembler. Fresh snapshots in
  `outputs/profit_causal_dataset_v1_2026-09-08/fresh/`. Oldclosed-position-only
  gain extractor is selected/bias-prone; do nottrainnewwholepopulationmodel onit.
  FreshLTAC illustrates genericMETARwronglocalday despitepassportdate_aligned,
  WUactualage65min vsfreshflag. Strictreceived/cutoff/day checksrequired.
- Final continuation proof22:53UTC: second naturalv2run22:51:24–32 passed;
  differentpassportgeneration,newcases0,epoch/firstcasehash/fullDB unchanged.
  Actual distributions ofall5variants identicalold/new for49/49same-inputevents.
  Directworker cachedcanary22:49:30–33 success,147fields,0requests/0bytes,0.959CPU-s;
  currentdirect18ZSHA now4c6474af45a34dc80318c85f27d78657ba885411da5af0eea1d2bb45eff8fc5b,
  pair12Zunchanged. Expectednextaligned18ZbaseSHAmustusethislatestdirectreceipt.
  Old18Zproductbeforecanary backedup on174 underfree_forecast_pair_v1/direct_canary_20260907T224930Z.
  `final_receipt.json` verifies17installedhashes,577registryentries,bothnaturalruns,
  bothledgers,pausedcities,70tests; source-cycleturnover/skill/execution/profitremainunproven.

## 2026-09-08 09:55 UTC — two-job server68 memory repair complete

- User approved lowering memory for official closeout and operational-edge shadow.
  Installed exact server-version candidates, not older local-root files. Read
  `docs/SERVER_MEMORY_REPAIR_2026-09-08.md` and source-cleanup coordination before
  any subsequent deployment. No paid API/source/city/physics/model/trading changes.
- Edge now streams cards and retains only original-selector winners for pending
  events. Offline same-input full five-file output hashes and token requests match;
  wall139→23s, RSS170→113MiB, swap103→0MiB. First naturalrun32s/105MiB/0swap;
  second25s succeeded. No business gates changed.
- Official8MiB cache could no longer serialize1,857 history rows, silently skipped
  checkpoint, reread526MiB journal. Bounded gzip8MiB compressed/32MiB expanded,
  streaming checksums/archive reads, earlier release of temporary input objects.
  All1,857 outcomes +49 requests match old full replay. Warm phase390→33s.
- Production cache primed only from verified full journal prefix +36 newer rows,
  with existing writer locks held; no latest-only seed. First naturalrun hit cache,
  finished09:51:06–09:54:54,186MiB/0swap/12.86CPU-s, vs lastold256MiB/8m37s.
  New914,664-byte cache remains valid for current526,803,237-byte journal afterrun.
- Installed09:49:39, backup stage .../memory_repair_20260908_v1/backups/20260908T094927.193216Z.
  Sixfiles,643/643identityPROVEN, quotas15%/256M and10%/160M unchanged; no timerstops.
  Installed hashes/rollback in outputs/server_memory_repair_2026-09-08/.
  Two old exact-summary tests still fail identically onbaseline andcandidate;
 70legacy tests +11targeted tests pass. Missingone localserverdependency fetched
 as source only. A broad data-export proposal was rejected and never executed;
 working fixtures stayed on68, evidence transferred only as metrics/checksums.
- Local root still older than server; tested release is in candidate/ evidence
  directory. Do not broad-sync local manifests. New registry hashes in coordination.
- This is a scoped operational repair, not proof of profit or entire-host capacity.
  Profit goal stays active; frozen paper experiments remain unchanged.

### 2026-09-09 12:33 UTC continuation
Server68 repair continued under existing user approval. New detailed section in
`docs/REMAINING_SERVER_REPAIRS_2026-09-09.md` records production hashes, backups,
full output-equivalence tests, restored scorer reports and remaining timeouts.
Final scorer canary22.81s (unchanged inputs); source/evaluation history retained.
Replacement encoding optimized, durable replay preserved; timeout risk and host
swap bursts still unresolved. No live/risk/orders/TG/resource-limit changes.
Final12:35 check: automatic changed-input scorer finished12:34:52 in28.42s,
338 evaluations; final-version unchanged-input canary22.81s also passed.
Replacement successfully staged next commit12:35:05; await normal recovery.
Critical12:40 UTC read-only position review: main natural paper bridge FAILS
STABILIZATION_FREEZE_DRIFT for work/run_transition_canary1_observer_v1.py.
Last main report10:28:46 UTC, not current; separate runtime manifests passing
DOES NOT prove stabilization freeze consistency. See latest section in remaining
server repairs. Reconcile authorized Canary repair/equivalence with frozen cohort
contract without bypassing freeze. No mutation performed during position review.
12:48 UTC update: Canary freeze blocker FIXED under explicit user authorization.
One proven-equivalent Canary hash revised;23/23 protection checks pass, negative
control still rejects drift. Main bridge actually completed12:47:28, fresh report,
16 backlog cards processed, all555 positions retained/no new entries. Details in
remaining server repairs and outputs/canary_freeze_repair_20260909/.

2026-09-09 13:08 UTC: user-authorized active paper city scope is now TEN:
WSSS EFHK EHAM LTFM HKO KAUS KHOU KORD KSEA KATL. See
 docs/TEN_CITY_ACTIVATION_2026-09-09.md. Policy/freeze/manifests reconciled23/23;
projected packet all10, main bridge succeeded13:07:11/no new entries.
Critical audit: new5 public AWC fresh14–16min,OMO13:00 obs received13:06:42/QCV,
but actual passport weather6–9hours old/source_missing. WU history73–75min old;
4/5 pair model today hourly_anchor_missing. Do NOT claim full operational
readiness, promote OMO authority, or weaken freshness. Five-city pilot remains5.

2026-09-09 13:43 UTC: current-observation repair installed/proven: passport had
conflated old high-water observation with current temperature. Existing AWC/NWS
current observation is now separate, maxima/aviation evidence unchanged. New5
actual passport and scope packet source_status complete, obs age10–26min.
Hourly runner now retains4 verified whole pairs and falls back only for missing
hourly anchor, <=24h/full-day checks unchanged. Today8/10 active cities available;
HKO/WSSS today remain unavailable because required full cycle exceeds age gate.
Need remaining-day model, not weaker coverage/freshness. NEW evidence epoch
`evidence_complete_day_pair_v1` under both free-model outputs; original DB retained,
not pooled into new scoreboard. Runtime/freeze checks clean. 86tests passed.
Exact hashes/backups/runtime proof and limitations:
docs/CURRENT_OBSERVATION_AND_HOURLY_REPAIR_2026-09-09.md.

2026-09-09 14:23 UTC: WSSS/HKO remaining-day repair now PROVEN in actual full and
10-city outputs (14:21:50/14:22:06): both `remaining_day_context` AVAILABLE, no
entry influence. New module core/asia_remaining_day_context_v1.py uses current
observation + reached max + complete remaining GFS/ICON hours, same-cycle midnight
bracket, <=30min observations,<=24h cycle; 6C bias disagreement rejects. Original
full-day availability/entry probabilities NOT replaced. New evidence epoch
`evidence_remaining_day_context_v2`, remaining_day_cases table7day retention;
older DBs preserved. 113 selected tests + shared-cache check passed.
WSSS old overlay replaced current firstseen with max firstseen; final ladder now
preserves separate current candidates from weather and canonical METAR states.
Contract picks newest valid proof (AWC batch/NOAA txt), preserving high-water roles.
HKO bottleneck was hourly run_live_preprint_pult_loop interval3600. Added bounded
weather-hko-source-refresh-v1.service/timer every5min, existing collector file lock
+120s CLI dedup; successful14:17 and14:20. No new provider/live/risk/Telegram.
Latest: WSSS29C/reached33,obs14:00 received14:00:54; HKO28.7/reached32.2,obs14:10
received14:20:36. Both raw/bias-adjusted max estimates equal reached max in snapshot.
See docs/ASIA_REMAINING_DAY_REPAIR_2026-09-09.md for hashes/backups/rollback.
CAUTION local ladder and HKO collector predate other production-only changes;
exact final deployed candidates in outputs/asia_remaining_repair_20260909/.
Never sync whole local tree to production. Freeze/manifests checked clean14:20.

2026-09-09 settlement read-only audit: fresh Gamma HTTP200 for16 events/10active
cities confirmed station/unit match.9NOAA_WRH +HKO; US5 explicitly Hourly Data,
EFHK/EHAM/LTFM/WSSS do NOT explicitly specify Hourly in current description.
8oldconfigsWU drift, runtime event contract recognizesNOAA. Major collect_noaa
closeout defect: query0000–2359same date but requires next-day observation to
finalize. KATL/KORD6–8Sep remainPARTIAL. No explicit US hourly filter or conditional
WU deadline transition in this adapter. HKO7–8Sep PROVEN. No production changes.
See docs/SETTLEMENT_ALIGNMENT_AUDIT_2026-09-09.md and saved16live rules in
outputs/settlement_alignment_audit_20260909/evidence.json. Do not equate operational
METAR/OMO max with official table settlement. Paused cities not covered.


## 2026-09-09 NOAA settlement repair
User authorized the four settlement fixes. Installed on server68 at 16:20:13 UTC; scoped registry follow-up 16:27:21; real empty-response handling 16:42:18. See `docs/NOAA_SETTLEMENT_REPAIR_2026-09-09.md` and `outputs/resolve_repair_20260909/`. Five production files changed; backups under matching output timestamps. Actual current source hashes in installed_hashes.json. Both runtime manifests and 23-file freeze verified, no drift. Only eight chosen current source URLs updated; LLBG and other cities outside scope keep previous precedence. WU registry remains fallback. New `core/noaa_wrh_settlement_v1.py`: station-local day UTC query + following day, NOAA table Hourly METAR/SPECI selector, native F/C Math.round, exact-event policy, ET deadline and verified WU Daily Observations fallback. Unknown rules/API errors never create outcomes; empty both sources never fabricate a temperature for lowest-bracket rule.
110 tests passed. First regular job 16:21:02–16:37:28 succeeded (cold journal rebuild; 256.1 MiB peak, 2 MiB swap). All six KATL/KORD Sep6–8 now PROVEN and F-native in production, exact identity PROVEN; their ranges match actual Gamma winners. KATL 94/82/88F; KORD 78/80/85F. Current report collection timestamp 16:25:54, actual publication proven by 16:37:28 completion. Second regular run 16:37:28 cache hit at16:37:46; do not assume overall warm runtime finished until fresh check. Important outstanding: downstream weather-five-city-error-score-v1 timed out16:38:28 after minute; model error-report consumer not proven refreshed. No live/orders/risk/Telegram/city scope/weights changes. Initial-publication timestamps remain unproven; frozen old finals preserved. Real WU fallback event not witnessed, only branch tests and authentic empty API response shape tested. Local clean finalizer/passport files now reflect exact production candidates (prior server-only additions included); dirty unified local edits preserved except8 URL literals.

Update: second official closeout regular run DID finish successfully 16:39:30 UTC: 2m02 wall, CPU15.844s, peak131.5MiB, swap0. Both first and second ordinary service executions now proven successful.

Error scorer update: second timeout16:40:39, another scheduled run16:43:09 active at last check. Do not equate Result=success on an active invocation with a completed run. Source closeout jobs succeeded twice; scoring consumer still needs separate repair.

2026-09-09 heating semantics repair: see docs/HEATING_SEMANTICS_REPAIR_2026-09-09.md and outputs/heating_semantics_repair_20260909/. User approved stale-weather and probability-target repair. Installed checked per-field heating_inputs, raw-METAR clock recovery (rounded obs_dt was after receipt), current source candidates for9 airports, and explicit research final YES/NO distributions. IMPORTANT: Transition Canary v1 value stage now rejects NEXT_REACHED as final-bucket valuation; newly evaluated cards no longer obtain value PROVEN from this wrong formula. Explicit freeze revision HEATING_SEMANTIC_GUARD_20260909T173250Z records semantic change. Existing lifecycle/portfolio state/real orders unchanged. Replacement final-bucket strategy and wind/cloud/history ablation not yet validated or activated.69tests +9station overlay replays passed. All evidence/rollback receipts retained. Local ladder remains older/dirty; exact deployed candidate in repair output directory. Do not treat changed code as profit proof or mark unavailable context fresh.
Heating follow-up: canonical WSSS17:30 METAR came through existing CheckWX17:31:40 but was excluded by AWC/NOAA-only helper. Added context_only route for CheckWX with exact source/station/raw-clock checks; official current/max roles remain unchanged.70tests pass. Canonical fixture/installed probe proves fresh WSSS context, not authority promotion. See v5 receipt/checkwx_context_proof.json. Need finish future held-out weather ablation; this task does not validate new model profitability.


## 2026-09-09 — ten-city heating delivery completed

See docs/TEN_CITY_HEATING_REPAIR_2026-09-09.md. Production passport 18:10:18 UTC, normal completion 18:10:55: all 10 temperatures fresh, 9 full airport weather contexts; HKO fresh temperature/RH/rain only, same-station wind/cloud unproven. All 10 final probabilities AVAILABLE_RESEARCH; not calibrated trading approval. 89 tests passed. Latest receipt outputs/ten_city_heating_repair_20260909/install_v2_receipt.json. Runtime scope is WSSS EFHK EHAM LTFM HKO KAUS KHOU KORD KSEA KATL; local scope config remains stale five. Exact deployed ladder candidate is in artifact candidate directory, not local work file. User authorized coordination; install window handed to thread 01a04d50-824b-73d2-b9ae-df17be299ada. No further server writes until released.

## 2026-09-09 18:33 UTC — context validation first offline pass

Read docs/TEN_CITY_CONTEXT_VALIDATION_2026-09-09.md. New local-only evaluator/exporter: core/ten_city_context_validation_v1.py, work/run_ten_city_context_validation_v1.py, work/export_ten_city_context_validation_v1.py. 39 tests passed. No deployment or server mutations. 464 pilot runs -> 140 hourly controls, 48 scored, 59 waiting labels,12 unavailable,21 old HKO missing station/high receipt. WSSS Sep9 FORWARD22 controls MAE baseline .9334,currentbias .8752; pre-first-max12 controls baseline1.6904,currentbias1.5174. NOT wind/cloud benefit. Main passport has10; paired pilot remains5 (no US rows). Weather candidate not trained/scored due insufficient historical fresh context/days and absent cutoff target family. Full validation NOT complete; do not claim calibrated model. Need matched ten-city journal including target family at cutoff + HKO high-water provenance, then chronological forward validation. Output evidence outputs/ten_city_context_validation_20260909/result/latest.json.

## 2026-09-09 18:54 UTC — current-bucket NO shadow added

User switched priority to adding NO. See docs/FINAL_BUCKET_CURRENT_NO_SHADOW_2026-09-09.md. New isolated core/final_bucket_no_shadow_v1.py + work/run_final_bucket_no_shadow_v1.py deployed on68; weather-final-bucket-current-no-shadow-v1 timer everyminute at:30. Reads production scope10/passport only; no new HTTP. Journal/latest under /opt/weather-hunt/state/server68/outputs/final_bucket_current_no_shadow_v1. Non-monetary candidates only: no portfolio positions/execution/PnL, no live/risk/Telegram changes. Uses FINAL_BUCKET complement, exact NO/native interval, minsize/depth, scenariofees explicitly unverified, diagnostic hold/exit based on remaining modelvalue not TP25. Defaults research edge.08, minsize costcap$5, .05fee scenario, -.10p stress; not calibrated/optimal. First18rows3candidates (EHAM18C,KHOU90F,KORD78F), first automatic18:54:30→33 successCPU.386s; aged snapshot blocked on repeat. 26tests pass, quickcheckok. Shared manifests/SHA256SUMS/freeze unchanged23pinsverified. Receipt outputs/final_bucket_no_shadow_20260909/install_receipt.json. No evidence of profitable NO or new financial paper entries; next step calibrate/fees/lifecycle separately.

## 2026-09-09 PSF HKO31→32

Canonical case docs/control_cases/HKO_2026-09-09_31_NO_REPRICING.md; registry id hong-kong-2026-09-09-31-no-repricing. Source evidence outputs/hko_20260909_psf. NO31 ask.19 depth31.27at13:31:05HKT; pilot originalready13:30:51 pNO.678 researchonly, separatev2ready13:41:20cannotbackdate. PilotHKO32.2 obs13:40received13:51:09, bookalreadybidNO31.999at13:51:07. MainHKOcollector32.2only14:36:50. Pilot sampled_high_water regressed32.2→32→31.5→31.3; repairneeded same-station/daymonotonic memory plusdelivery. Do not globallysaytemperatureonly14:36: fasterpilotprovedotherwise. OfficialHKOcloseoutstillpendingin18:51:33UTCsnapshot. 11scopedownerschecked (totalunknown); noeconomicentryestablished. NewNOinstalledaftereventcannotclaimcapturedcase; alsoitsminsize-onlyshadowrecipefailsprojectgross$1flooratverycheapasks (5*.19=.95), recordrepairhypothesis, no productioneditsmadeinPSF. Canonicalregistry/contractupdated,5testspass; PSFgenericquickvalidationblockedmissingPyYAMLonly. Casepartial, repairforwardpending.

## 2026-09-09 — isolated current NO paper environment
User authorized working NO paper. Installed weather-current-no-paper-v1 on server68, isolated output /opt/weather-hunt/state/server68/outputs/current_no_paper_v1. Activation 19:23:28Z, $100 virtual wallet, cap $5/entry, ten production stations. See docs/CURRENT_NO_PAPER_ENVIRONMENT_2026-09-09.md and outputs/no_paper_environment_20260909 receipts. This is a distinct monetary PAPER owner, unlike final_bucket_current_no_shadow_v1. Do not merge PnL or backfill historical screenshots. Scenario fees and uncalibrated probability remain limitations. Shared production manifests/freeze/main portfolio unchanged. Check fresh runtime before claiming positions or profits.

2026-09-09 19:55Z: user authorized ten-city delivery/context validation. Re-export/evaluation outputs/ten_city_followup_20260909:150 hourlycontrols,48scored,0contextcandidate evaluations. Installed isolated weather-ten-city-validation-recorder-v1 all10active; output /opt/weather-hunt/state/server68/outputs/ten_city_validation_recorder_v1, ownSQLite+latest, no network/trading writes. See docs/TEN_CITY_DELIVERY_CONTEXT_FOLLOWUP_2026-09-09.md. First snapshot shows stale passport>180s; temp EFHK/EHAM/KAUS/LTFM >30min; wind additionallyKATL/KHOU/KSEA;HKO no ownwindcloud. This is one sample, not provider-dead proof. New US raw records still need matched forecasting/target-family adapter for calibration. No new weights or benefit proof. 13tests passed. Preserve separate paper NO owner.

2026-09-09 20:09Z: installed ten_city_validation_recorder_v2 with compact exact-event contract registry and direct hourly forecast curves, preserving cutoff receipts/SHA. v1 disabled after successful canary, oldDB retained.19event-days all10stations havecontracts and2–3available-at-cutoffcurves. See docs/CONTRACT_CURVE_RECORDER_2026-09-09.md. Firstcanary rejected oversizedladder; switched to904KBcontractregistry before activation. Tests5pass,SQLiteok,regularservice success. Overall ladder/passport cadence NOT yet changed: shared80eventcollector requires active/full-snapshot split preserving openposition quotes; don't simply publish10citypartial overfullsnapshot. No freshness weakening or modelpromotion.

2026-09-09 20:22Z server68 load user priority: installed aggregate research slice CPUQuota50%(0.5CPU total),CPUWeight10 for30queue scheduled services via new99dropins. Existingindividualcaps retained; noforcedstop, applynextinvocation. Mainweather/ladder/passport/naturalbridge/currentNO untouched; successful completionsafterinstall. Resource receipt /opt/weather-hunt/state/server68/outputs/stability_resource_repair_20260909/receipt.json. Notproofserverfullystable: otherbackgroundworkersoutsidequeue andhighload remain. See docs/SERVER68_AGGREGATE_RESEARCH_LIMIT_2026-09-09.md. HealthFAIL isUSresearchsnapshot10.042min vs10mincadence,mainPASS. QueueBROKEN isintentionalremaininggainExecCondition skip,needsDEFERRED semantics. Error-scorestorage full isbeingworked bycoordchat01a04d50; do notparallelmutateDB. Sharedcode/manifestsunchanged.

## 2026-09-10 — Current NO admission repair v2

After three exact-bucket NO settlement losses, user authorized repair. Installed
on server68 at 06:22:22Z after stopping only the isolated timer and taking a
narrow backup. The current NO wallet now blocks new entry unless final/timing
calibration is explicitly validated, the bucket is not already reached, the
local high-water time is same-day, ask >=0.005, full bid/ask depth exists, and
external paper ownership is clear. Existing six open/four closed positions,
cash86.13901 and realized PnL-0.15933 were preserved; old positions are
settlement-managed and uncalibrated model exits are disabled. Migration accepts
only previous identity8d6f6c...; installed identityf07a3c3.... Canary+production
SQLite integrity ok, owner registry PROVEN, two ordinary cycles successful, no
new opens. 81 selected tests pass. Timer active. No live/orders/risk/Telegram,
weather source, city scope, or main portfolio changes. See
docs/CURRENT_NO_ADMISSION_REPAIR_V2_2026-09-10.md and
outputs/current_no_three_losses_2026-09-10/repair_receipt.json.
