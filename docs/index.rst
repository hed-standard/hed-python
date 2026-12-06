.. meta::
   :description: Python tools for HED (Hierarchical Event Descriptors) validation, analysis, and BIDS integration in neuroscience
   :keywords: HED, hierarchical event descriptors, Python, validation, BIDS, neuroscience, event annotation, metadata, analysis tools

Python HEDTools
===============

Welcome to the Python HEDTools documentation!
This package provides comprehensive tools for working with
**Hierarchical Event Descriptors (HED)** - a standardized framework
for annotating events and experimental metadata in neuroscience and beyond.
HED is integrated into major neuroimaging standards:

* `BIDS <https://bids.neuroimaging.io/>`_ (Brain Imaging Data Structure)
* `NWB <https://www.nwb.org/>`_ (Neurodata Without Borders)

This package enables you to validate, analyze, and manipulate HED annotations
in various formats:

* **Validation**: Verify HED annotations against official schemas
* **Analysis**: Search, filter, and summarize HED-annotated data
* **BIDS integration**: Full support for BIDS dataset validation and processing
* **NWB support**: Read and write HED annotations in NWB files using `ndx-hed <https://www.hedtags.org/ndx-hed>`_
* **Multiple formats**: Work with JSON sidecars, TSV files, Excel spreadsheets

.. toctree::
   :maxdepth: 2

   User guide <user_guide>
   Search implementations <search_details>
   Tool guide <tool_guide>
   API <api/index>

* :ref:`genindex`
