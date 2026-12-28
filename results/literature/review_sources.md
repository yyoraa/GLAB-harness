# GLAB启动文献与数据资源核查（2026-12-19）

先复用已有综述的文献入口，再查原文。优先 Wang 2026 和 Soulignac 2025；遥感产品用于候选湖泊和时空搜索线索，实测数据另按观测记录处理。下面仅核查资源，尚未导入为事件，也未完成人工验证。

## Wang2026: Bibliometric analysis of freshwater algal blooms (1907–2024): Progress in monitoring and management
[论文与DOI](https://www.sciencedirect.com/science/article/pii/S2211926426000433) · 10.1016/j.algal.2026.104558

- 范围：18,661 publications, 1907–2024; HydroLAKES name matching associates 3,845 publications with approximately 300 lakes in >60 countries.
- 可用性核查：Publisher abstract/section snippets verified. Complete publication export, lake list and supplement not located; no claim they are publicly downloadable.
- 复用：Priority bibliography seed: retrieve lake-specific original studies and broaden lake names, local synonyms, topics and search terms.
- 边界：Bibliometric publications are not independent events; 18,661 is this search corpus, not all global bloom evidence. Name matching misses aliases/unnamed water bodies; includes inland waters beyond lakes.

## Soulignac2025: A global overview of the impacts of phytoplankton blooms on lake and reservoir ecosystem services
[论文与DOI](https://iopscience.iop.org/article/10.1088/1748-9326/ae2696) · 10.1088/1748-9326/ae2696

- 范围：129 articles screened for extraction; final 48 impact studies, 24 lakes plus 33 reservoirs in 26 countries. Do not confuse these units.
- 可用性核查：Publisher-indexed methods/results and author institutional record verified. Paper explicitly references table S1 (articles), table S2 (water bodies), figure S1 (extraction questionnaire). Direct publisher PDF returned 403 here; supplementary files not downloaded or inspected.
- 复用：Most directly reusable documentary startup source: follow tables S1/S2 to originals; adapt five-part questionnaire and independent double extraction; citation snowballing.
- 边界：Impact-focused, not all blooms; geographic/reporting bias. Review does not supply event ground truth without original evidence verification.
- [相关原始入口](https://www.ufz.de/index.php?en=20939&pub_id=31964)

## Hou2022: Global mapping reveals increase in lacustrine algal blooms over the past decade
[论文与DOI](https://www.nature.com/articles/s41561-021-00887-x) · 10.1038/s41561-021-00887-x

- 范围：1982–2019 Landsat; 248,243 freshwater lakes evaluated, 21,878 bloom-affected lakes. Public aggregate product describes maximum extent and occurrence, whole-period and decadal.
- 可用性核查：Author lab download page verified, linking OSF jz2e4 and lake.geodata.cn. Figshare API article 19401236 returned 200 and product metadata but empty files list; saved metadata locally. Alternative OSF archive not downloaded.
- 复用：Lake-name/geometry search seeds and geographic strata; identify under-covered candidate lakes, then independently seek documentary evidence.
- 边界：Satellite-derived aggregates, not documentary or independently human-confirmed event labels; no onset/end from decadal aggregates. Cannot use as independent truth for validating same imagery.
- [相关原始入口](https://garslab.com/data/global-lake-algal-bloom/)
- [相关原始入口](https://osf.io/jz2e4/)
- [相关原始入口](https://api.figshare.com/v2/articles/19401236)

## Wang2025: Global elevation of algal bloom frequency in large lakes over the past two decades
[论文与DOI](https://academic.oup.com/nsr/article/12/3/nwaf011/7951978) · 10.1093/nsr/nwaf011

- 范围：1,956 large freshwater lakes/reservoirs >50 km²; daily MODIS observations, 2003–2022.
- 可用性核查：Zenodo API 14799491 returned 200. Verified two files: Daily bloom frequency across 1,956 lakes from 2003 to 2022.xlsx (72,752,027 bytes), GLAKES_HydroLAKES_id.xlsx (118,712 bytes). Metadata saved. File contents not downloaded in this check. Archive has earlier title Algal blooms intensify in global large lakes over the past two decades; DOI matches final publication.
- 复用：Lake-ID crosswalk plus date-range hints for documentary retrieval; compare search coverage by lake/year; preserve satellite provenance.
- 边界：Remote-sensing-derived frequencies are not independent documentary events or exact duration labels; large-lake restriction and observation gaps.
- [相关原始入口](https://zenodo.org/records/14799491)
- [相关原始入口](https://zenodo.org/api/records/14799491)

## Mantzouki2018: A European Multi Lake Survey dataset of environmental variables, phytoplankton pigments and cyanotoxins
[论文与DOI](https://www.nature.com/articles/sdata2018226) · 10.1038/sdata.2018.226

- 范围：369 European lakes, summer 2015 snapshot survey, standardized in-situ nutrients/pigments/cyanotoxins.
- 可用性核查：Author institutional paper confirms EDI CSV EMLSdata_10Aug_afterRev_dateformated.csv; dataset DOI 10.6073/pasta/dabc352040fa58284f78883fa9debe37 verified in author institutional dataset record. EDI metadata endpoint returned 403 in this environment; CSV not downloaded.
- 复用：Independent field-sampling evidence pool with sample dates and measurements, useful for measurement validation and lake-name seeds; import under observation schema with analytical thresholds.
- 边界：One-time samples do not establish full bloom start/end, nor all 369 lakes as bloom-positive. Europe/productive-lake selection bias; detection thresholds must be explicit.
- [相关原始入口](https://pure.knaw.nl/portal/nl/datasets/the-european-multi-lake-survey-emls-dataset-of-physical-chemical-/)
- [相关原始入口](https://doi.org/10.6073/pasta/dabc352040fa58284f78883fa9debe37)
- [相关原始入口](https://dspace.stir.ac.uk/bitstream/1893/28264/1/MantzoukiEuropeanMultiLakeSurveydataset.pdf)

## Ho2019: Widespread global increase in intense lake phytoplankton blooms since the 1980s
[论文与DOI](https://www.nature.com/articles/s41586-019-1648-7) · 10.1038/s41586-019-1648-7

- 范围：71 large lakes across 33 countries, 1984–2012 Landsat peak summertime bloom intensity.
- 可用性核查：Publisher Data availability statement specifies Supplementary Table 1 for lake trend estimates, pathway categories, drivers. Author GitHub Global_blooms repository public; warns historical GEE collection removal requires modification. Supplementary table not downloaded.
- 复用：Smaller manageable lake seed set plus cited historical case literature; use original documentary citations to reconstruct evidence.
- 边界：Remote-sensing trend analysis is not independent event ground truth. Method has published concerns about vegetation confounding and sparse observations; retain concern and reply when interpreting.
- [相关原始入口](https://github.com/jeffcfho/Global_blooms)
- [相关原始入口](https://doi.org/10.1038/s41586-021-03254-3)

## 启动agent应交付什么

1. 综述与数据资源表，逐项记录能否下载及核查日期。
2. 回溯综述表格和参考文献，按DOI/标题去重，保留“从哪篇综述发现”的来源链。
3. 建立湖泊别名、国家、时间范围线索，再交Main分派区域与语言检索。
4. 每个实际事件仍回到原始论文/政府记录/现场报道提取证据。
5. 独立保留区域探索任务，避免现有热门综述决定全部覆盖。

文献数≠湖泊数≠采样数≠事件数。以上任何一项都不能单独回答“全球全部有多少事件”。
