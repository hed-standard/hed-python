---
myst:
  html_meta:
    description: Tool guide for hedtools - the analysis, BIDS and utility tools in hed.tools, and how Event-context groups are generated
    keywords: HED tools, hedtools, analysis tools, BIDS, EventManager, Event-context, event context, temporal scope, summaries
---

```{index} tools, analysis tools, EventManager, Event-context, event context
```

# Tool guide

The `hed.tools` package holds the tools that work on HED-annotated data after it has been validated: analysis of events and tags, access to BIDS datasets, and general utilities. This page gives an overview of the package ({ref}`tools overview <hed-tools-overview>`) and describes how `Event-context` groups are generated ({ref}`Event-context generation <hed-event-context-generation>`). The classes and functions are documented in the [API reference](api/tools.rst).

(hed-tools-overview)=

## The tools package

The package has three subpackages.

### Analysis tools

`hed.tools.analysis` works on the assembled annotations of tabular files.

| Module                                   | Contents                                                                                     |
| ---------------------------------------- | -------------------------------------------------------------------------------------------- |
| `event_manager`                          | `EventManager`: the events of temporal extent of a tabular file and their event contexts     |
| `temporal_event`                         | `TemporalEvent`: a single event process with its start and end times                         |
| `hed_tag_manager`                        | `HedTagManager`: the HED tags of a tabular file, with or without event context               |
| `hed_tag_counts`                         | `HedTagCount`, `HedTagCounts`: counts of the HED tags in tabular files                       |
| `hed_type`, `hed_type_manager`           | `HedType`, `HedTypeManager`: a type tag such as `Condition-variable` and its context         |
| `hed_type_defs`, `hed_type_factors`      | `HedTypeDefs`, `HedTypeFactors`: the definitions and the factor vectors of a type tag        |
| `hed_type_counts`                        | `HedTypeCount`, `HedTypeCounts`: counts for one type tag such as `Condition-variable`        |
| `event_checker`                          | `EventChecker`, `EventsChecker`: checks of the quality of event-level annotations            |
| `events_summary`                         | `EventsSummary`: a summary of the tag coverage and quality of a tabular file                 |
| `tabular_summary`, `column_name_summary` | `TabularSummary`, `ColumnNameSummary`: summaries of the columns and values of tabular files  |
| `annotation_util`                        | Functions that convert between sidecars and spreadsheets and that generate sidecar templates |
| `key_map`, `file_dictionary`             | `KeyMap`, `FileDictionary`: supporting maps of column values and of files                    |

### BIDS tools

`hed.tools.bids` represents a BIDS dataset for HED processing.

| Module                                  | Contents                                                                             |
| --------------------------------------- | ------------------------------------------------------------------------------------ |
| `bids_dataset`                          | `BidsDataset`: the HED-relevant contents of a BIDS dataset                           |
| `bids_file_group`                       | `BidsFileGroup`: the files of a dataset that have one suffix, such as `events`       |
| `bids_file`                             | `BidsFile`: a single BIDS file and its entities                                      |
| `bids_tabular_file`,`bids_sidecar_file` | `BidsTabularFile`, `BidsSidecarFile`: a tabular file with its sidecar, and a sidecar |
| `bids_util`                             | Functions for schema loading, file name parsing and sidecar inheritance              |

### Utilities

`hed.tools.util` holds general helpers: `data_util` (data frames), `io_util` (file names and paths) and `schema_util` (flattening a schema into a table).

(hed-event-context-generation)=

## Event-context generation

```{note}
This section is the design for the generation of `Event-context` groups. It was written as part of the HED specification and moved here when the specification stopped stating how a tool generates the group. The generator in hedtools does not yet follow every rule below (see hed-python issue #1509), and the design is under revision.
```

The [HED specification](https://www.hedtags.org/hed-specification) states the rules that an `Event-context` group must satisfy wherever it appears (section 3.2.8.5): at most one `Event-context` group in the annotation of an event marker, no tag outside an inner group, no curly brace column reference, no `Def-expand` group at any level, and timeline tables only. It does not state how the group is generated. This section does.

### Event contexts

Event annotations generally focus on describing what happened at the instant an event was initiated. However, the details of the setting in which the event occurs also influence neural responses. If a movie is playing between an `Onset` and an `Offset` for a `PlayMovie` definition, the events that occur in between should inherit the information that a particular movie is playing without requiring the user to explicitly enter those tags for every intervening event.

The process of event context mapping should be deferred until analysis time because other events might be added to the timeline table after the initial annotation of the recording. For example, a user might run a tool to mark blink or other features as events prior to doing other analyses. HED uses the `Event-context` tag to accomplish the required context mapping.

In normal usage, the `Event-context` tag is not used directly by annotators. Rather, tools insert the `Event-context` tag at analysis time to handle the implicit context created by events of temporal extent, and replace any `Event-context` group already present.

### Generation rules

An `Event-context` group records the event processes that are ongoing at the time of an event marker, for example an image displayed from its `Onset` until its `Offset`. The group is generated during event processing, after every column reference has been substituted. A tool that generates `Event-context` groups first removes every `Event-context` group already present at the event marker, whether written by an annotator or generated earlier.

A tool generates the group for an event marker from the event processes of the table:

- Only events of temporal extent are event processes: an event started by an `Onset` group and an event given by a `Duration` group, with or without `Delay`. A point event contributes no entry: an annotation outside such groups, a group in which `Delay` is the only reserved tag, and an `Inset` group, which marks a time point within an ongoing process.
- A process is ongoing at an event marker when the time of the marker is later than the start of the process and earlier than its end. A process is not in the context of the marker at which it starts, nor in the context of the marker at which it ends.
- The start of a process is the time of the row that holds its `Onset` or `Duration` group, plus the value of any `Delay` in that group.
- A process started by an `Onset` group ends at its `Offset`, at the next `Onset` for the same definition and value, or at the end of the table. A process given by a `Duration` group ends at its start plus the duration.
- The entry for a process is its `Onset` or `Duration` group with the `Onset` or `Duration` tag and any `Delay` tag removed. The entry is itself a group: `(Def/PlayMovie, (Label/Clip1), Onset)` gives the entry `(Def/PlayMovie, (Label/Clip1))`, and `(Duration/2 s, Delay/1 s, (Sound))` gives the entry `((Sound))`.
- An entry does not contain a `Def-expand` group: each `Def-expand` group of the process's group is replaced in the entry by its equivalent `Def` tag, so `((Def-expand/PlayMovie, (Image)), Onset)` gives the entry `(Def/PlayMovie)`. An `Event-context` group contains no `Definition` tag.
- The generated group has the form `(Event-context, (entry, entry, ...))`: a single inner group that holds the entries of all the ongoing processes. An event marker with no ongoing process gets no `Event-context` group.
- A row whose `onset` value is `n/a` has no time: it gets no `Event-context` group, and a `Duration` group in it is in the context of no event marker.

### Example

The following table shows the `Event-context` groups generated for a table in which a movie plays from 1.0 s to 5.0 s and a sound lasts from 2.5 s to 4.5 s.

| onset | Annotation of the row                    | `Event-context` group generated for the row                    |
| ----- | ---------------------------------------- | -------------------------------------------------------------- |
| 1.0   | `(Def/PlayMovie, (Label/Clip1), Onset)`  | none: the movie is not in the context of its own start         |
| 2.0   | `Agent-action, Blink`                    | `(Event-context, ((Def/PlayMovie, (Label/Clip1))))`            |
| 2.5   | `Sensory-event, (Duration/2 s, (Sound))` | `(Event-context, ((Def/PlayMovie, (Label/Clip1))))`            |
| 3.0   | `Agent-action, Blink`                    | `(Event-context, ((Def/PlayMovie, (Label/Clip1)), ((Sound))))` |
| 5.0   | `(Def/PlayMovie, Offset)`                | none: the movie has ended, and the sound ended at 4.5 s        |
| 6.0   | `Agent-action, Blink`                    | none                                                           |

### Known limitation

Two processes whose groups are the same once the `Onset` or `Duration` tag is removed give equal entries. For example, `(Duration/5 s, (Sound))` in rows at 1.0 s and 2.0 s gives two `((Sound))` entries at an event marker at 3.0 s, and a group with two equal entries is a repeated expression (`TAG_EXPRESSION_REPEATED`). How the generator handles this case is not yet decided.
