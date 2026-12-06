# C1 and SEBI synthetic coverage plan

Status: baseline inspection before adding any C1/SEBI bank coverage. These are development design hypotheses, not verified bank controls or regulator interpretations. Original RIA files will remain unchanged.

## C1 original input

- SHA-256: `567d6a1f3dd94fd37be92c954b63a3f046a2a8dadced3ec6dc5599cbe0ba77ef`
- Obligations: 6
- Reusable concept families: Dematerialised note issuance and transfer; Minimum securitisation note ticket size; SPE agreement and operational arrangements; Amortised-value transfer exception; External public-offer reference and transitional notes

### c9bb9731-49ec-5a84-a05b-d37e9e7ebd29

- **Original statement:** The issuance, holding, and subsequent transfer of securitisation notes must be in dematerialised form.
- **Source citation:** 2. On a review, and in exercise of the powers conferred by the Section 45L of the Reserve Bank of India Act, 1934, the Reserve Bank being satisfied that it is necessary and expedient in the public interest so to do, hereby issues the Amendment Directions hereinafter specified.
3. The Amendment Directions shall come into effect from April 01, 2027.
4. The Amendment Directions modify the [<u>Reserve Bank of India (All India Financial</u>](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=12976) <u>Institutions - Securitisation Transactions) Directions, 2025</u> as under: (1) Para 26 shall be substituted by the following, namely: "26. The issuance, holding and subsequent transfer of securitisation notes under these Directions shall only be in a dematerialised form. The minimum ticket size shall be ₹1 Crore at the time of issuance as well as at any subsequent transfers. The originator shall ensure that the agreement with the SPE requires the latter to put in place necessary arrangements with entities such as the registrar, depository, stock exchange etc., as may be applicable, to ensure compliance with the minimum ticketsize requirement. Provided that securitisation notes with amortisation structures shall be permitted to be traded at amortised value, if the ticket size falls below ₹1 crore. Explanation: Ticket size, for the purpose of these directions, refers to the size of investment by a single investor."
- **Normalized domain:** securitisation
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** under these Directions
- **Required action:** ensure issuance, holding, and subsequent transfer of securitisation notes are in dematerialised form
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 9f48ee0f-a1c9-53bc-9993-f5504f4386c0

- **Original statement:** The minimum ticket size for securitisation notes shall be ₹1 Crore at the time of issuance and at any subsequent transfers.
- **Source citation:** 2. On a review, and in exercise of the powers conferred by the Section 45L of the Reserve Bank of India Act, 1934, the Reserve Bank being satisfied that it is necessary and expedient in the public interest so to do, hereby issues the Amendment Directions hereinafter specified.
3. The Amendment Directions shall come into effect from April 01, 2027.
4. The Amendment Directions modify the [<u>Reserve Bank of India (All India Financial</u>](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=12976) <u>Institutions - Securitisation Transactions) Directions, 2025</u> as under: (1) Para 26 shall be substituted by the following, namely: "26. The issuance, holding and subsequent transfer of securitisation notes under these Directions shall only be in a dematerialised form. The minimum ticket size shall be ₹1 Crore at the time of issuance as well as at any subsequent transfers. The originator shall ensure that the agreement with the SPE requires the latter to put in place necessary arrangements with entities such as the registrar, depository, stock exchange etc., as may be applicable, to ensure compliance with the minimum ticketsize requirement. Provided that securitisation notes with amortisation structures shall be permitted to be traded at amortised value, if the ticket size falls below ₹1 crore. Explanation: Ticket size, for the purpose of these directions, refers to the size of investment by a single investor."
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_GROUNDING_INVALID", "UNSUPPORTED_NORMALIZATION"]

### 93d51c6d-f2bd-513f-8c9d-f1f68b0f09f7

- **Original statement:** The originator shall ensure that the agreement with the SPE requires the SPE to put in place necessary arrangements with entities such as the registrar, depository, and stock exchange to ensure compliance with the minimum ticket size requirement.
- **Source citation:** 2. On a review, and in exercise of the powers conferred by the Section 45L of the Reserve Bank of India Act, 1934, the Reserve Bank being satisfied that it is necessary and expedient in the public interest so to do, hereby issues the Amendment Directions hereinafter specified.
3. The Amendment Directions shall come into effect from April 01, 2027.
4. The Amendment Directions modify the [<u>Reserve Bank of India (All India Financial</u>](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=12976) <u>Institutions - Securitisation Transactions) Directions, 2025</u> as under: (1) Para 26 shall be substituted by the following, namely: "26. The issuance, holding and subsequent transfer of securitisation notes under these Directions shall only be in a dematerialised form. The minimum ticket size shall be ₹1 Crore at the time of issuance as well as at any subsequent transfers. The originator shall ensure that the agreement with the SPE requires the latter to put in place necessary arrangements with entities such as the registrar, depository, stock exchange etc., as may be applicable, to ensure compliance with the minimum ticketsize requirement. Provided that securitisation notes with amortisation structures shall be permitted to be traded at amortised value, if the ticket size falls below ₹1 crore. Explanation: Ticket size, for the purpose of these directions, refers to the size of investment by a single investor."
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** The originator shall ensure that the agreement with the SPE requires the latter to put in place necessary arrangements with entities such as the registrar, depository, stock exchange etc., as may be applicable, to ensure compliance with the minimum ticketsize requirement.
- **Conditions:** []
- **Parameters / thresholds:** [{"currency": "INR", "name": "minimum ticket size", "source_excerpt": "minimum ticket size", "unit": "Crore", "value": 1}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** 2027-04-01
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 77c370de-0006-5b1b-af5e-aad75dfa0dfd

- **Original statement:** Securitisation notes with amortisation structures shall be permitted to be traded at amortised value if the ticket size falls below ₹1 crore.
- **Source citation:** 2. On a review, and in exercise of the powers conferred by the Section 45L of the Reserve Bank of India Act, 1934, the Reserve Bank being satisfied that it is necessary and expedient in the public interest so to do, hereby issues the Amendment Directions hereinafter specified.
3. The Amendment Directions shall come into effect from April 01, 2027.
4. The Amendment Directions modify the [<u>Reserve Bank of India (All India Financial</u>](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=12976) <u>Institutions - Securitisation Transactions) Directions, 2025</u> as under: (1) Para 26 shall be substituted by the following, namely: "26. The issuance, holding and subsequent transfer of securitisation notes under these Directions shall only be in a dematerialised form. The minimum ticket size shall be ₹1 Crore at the time of issuance as well as at any subsequent transfers. The originator shall ensure that the agreement with the SPE requires the latter to put in place necessary arrangements with entities such as the registrar, depository, stock exchange etc., as may be applicable, to ensure compliance with the minimum ticketsize requirement. Provided that securitisation notes with amortisation structures shall be permitted to be traded at amortised value, if the ticket size falls below ₹1 crore. Explanation: Ticket size, for the purpose of these directions, refers to the size of investment by a single investor."
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_GROUNDING_INVALID", "UNSUPPORTED_NORMALIZATION"]

### 9191b9d3-7d97-55ae-8881-7d93d6464305

- **Original statement:** With respect to the offer of securitisation notes to the public, Regulation 21 of SEBI (Issue and Listing of Securitised Debt Instruments and Security Receipts) Regulations, 2008, as amended from time to time, shall be complied with.
- **Source citation:** (2) Para 27 shall be substituted by the following, namely: "27. With respect to offer of securitisation notes to the public, Regulation 21 of SEBI (Issue and Listing of Securitised Debt Instruments and Security Receipts) Regulations, 2008, as amended from time to time, shall be complied with." (3) Paragraph 27A shall be inserted as below: "27A. Transactions in securitisation notes issued prior to April 01, 2027, shall also be undertaken in compliance with the requirements mentioned in Paragraph 26 & 27 above."
- **Normalized domain:** Securitisation
- **Requirement type:** EXTERNAL_REGULATORY_REFERENCE
- **Applicability:** With respect to the offer of securitisation notes to the public
- **Required action:** Regulation 21 of SEBI (Issue and Listing of Securitised Debt Instruments and Security Receipts) Regulations, 2008, as amended from time to time, shall be complied with.
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "UNSUPPORTED_REQUIREMENT_TYPE"]

### 701b2892-f396-5c57-883c-f08abf560893

- **Original statement:** Transactions in securitisation notes issued prior to April 01, 2027, shall be undertaken in compliance with the requirements mentioned in Paragraph 26 and 27.
- **Source citation:** (2) Para 27 shall be substituted by the following, namely: "27. With respect to offer of securitisation notes to the public, Regulation 21 of SEBI (Issue and Listing of Securitised Debt Instruments and Security Receipts) Regulations, 2008, as amended from time to time, shall be complied with." (3) Paragraph 27A shall be inserted as below: "27A. Transactions in securitisation notes issued prior to April 01, 2027, shall also be undertaken in compliance with the requirements mentioned in Paragraph 26 & 27 above."
- **Normalized domain:** investments_securities
- **Requirement type:** EXTERNAL_REGULATORY_REFERENCE
- **Applicability:** Transactions in securitisation notes issued prior to April 01, 2027
- **Required action:** undertake transactions in compliance with the requirements mentioned in Paragraph 26 and 27
- **Conditions:** [{"currency": null, "field": "issuance_date", "operator": "LESS_THAN", "source_excerpt": "issued prior to April 01, 2027", "unit": null, "value": "2027-04-01"}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_REQUIREMENT_TYPE"]

## SEBI original input

- SHA-256: `ef0b67217d360c64aa78bf279b440dd59834997288d08d4a9cd8e89d34682b68`
- Obligations: 31
- Reusable concept families: Issue data and prospectus disclosure; ASBA form availability and unique numbering; Investor onboarding, PAN and depository validation; Bid amount, lot and price validation; Fund blocking and unblocking authorization; Bid revision, allocation and allotment procedures

### 80510f6c-c94b-5656-975a-3bb3413c6e0b

- **Original statement:** Merchant bankers to an issue shall provide the company name, type of issue, issue opening date, issue closing date, price or price band, bid lot, other relevant details, and a soft copy of the prospectus or abridged prospectus to the stock exchanges at least two days before the opening of the public issue.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** issue_management
- **Requirement type:** REPORTING_REQUIREMENT
- **Applicability:** Unknown
- **Required action:** provide the company name, type of issue, issue opening date, issue closing date, price or price band, bid lot, other relevant details, and a soft copy of the prospectus or abridged prospectus to the stock exchanges
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "before the opening of the public issue", "unit": null, "value": null}]
- **Parameters / thresholds:** [{"currency": null, "name": "deadline_offset", "source_excerpt": "at least two days before the opening of the public issue", "unit": "days", "value": 2}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### d1782735-5b3c-5826-9f2b-2fcd48606b78

- **Original statement:** Stock exchanges shall ensure that the details furnished by the merchant banker are duly filled in the ASBA form for a specific public issue before making the form available on their websites.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** issue_management
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** ensure that the details furnished by the merchant banker are duly filled in the ASBA form for a specific public issue before making the form available on their websites
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "before making the form available on their websites", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 1fc3f925-fb51-5648-8433-992b6491284d

- **Original statement:** Stock exchanges shall ensure that the ASBA form for a specific public issue is made available on their websites at least one day before the opening of the public issue.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** issue_management
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** make available the ASBA form for a specific public issue on their websites at least one day before the opening of the public issue
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "before the opening of the public issue", "unit": null, "value": null}]
- **Parameters / thresholds:** [{"currency": null, "name": "availability_lead_time_days", "source_excerpt": "at least one day before the opening of the public issue", "unit": "days", "value": 1}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### d0bf434c-872b-5844-af65-76a01470c5f6

- **Original statement:** Stock exchanges shall ensure that a unique application number is generated for every ASBA form downloaded and printed from their websites.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** ensure that a unique application number is generated for every ASBA form downloaded and printed from their websites
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "every ASBA form downloaded and printed from their websites", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 2695db40-67ce-5475-9de6-a85b3fed7ba6

- **Original statement:** Stock exchanges shall ensure that investors have online access to the soft copy of the abridged prospectus or prospectus of the public issue.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** issue_management
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** ensure that investors have online access to the soft copy of the abridged prospectus or prospectus of the public issue
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 51b973ae-cfb3-5575-9b4d-0a6e346c30dc

- **Original statement:** Stock exchanges shall ensure that investors can take a print of a bid revision form for revisions of bids.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** Stock exchanges shall ensure that investors can take a print of a bid revision form for revisions of bids.
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 8ceb4027-250e-557a-aea1-07ffc960a7e3

- **Original statement:** Merchant bankers and SCSBs shall provide a hyperlink to BSE or NSE websites for the ASBA facility on their websites.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** issue_management
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** provide a hyperlink to BSE or NSE websites for the ASBA facility on their websites
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 6efe8ded-7be4-54f7-b27e-6dd3dd1ce5c2

- **Original statement:** All intermediaries shall

comply with the instructions contained in the circular regarding the ASBA facility in public issues.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** comply with the instructions contained in the circular regarding the ASBA facility in public issues.
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 7aad6268-40f6-508b-81b4-da28d9fdd4fe

- **Original statement:** The price per share in the bid must be entered in figures and must be in multiples of Re. 1/- only.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** Enter the price per share in figures in multiples of Re. 1/- only
- **Conditions:** [{"currency": null, "field": "price_per_share", "operator": "multiple_of", "source_excerpt": "must be in multiples of Re. 1/- only", "unit": "Re.", "value": 1}]
- **Parameters / thresholds:** [{"currency": null, "name": "price_multiple", "source_excerpt": "multiples of Re. 1/- only", "unit": "Re.", "value": 1}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 59ef416c-7a1c-5be6-bd9c-9fba516668a5

- **Original statement:** The amount to be blocked for a bid must equal the highest amount of the bid options, calculated as the number of equity shares bid for multiplied by the price per share.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** The amount to be blocked for a bid must equal the highest amount of the bid options, calculated as the number of equity shares bid for multiplied by the price per share.
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 64c2b0a1-3388-5375-9470-5243fd71fb6e

- **Original statement:** For bids at the cut-off price, the amount to be blocked shall be the number of shares bid multiplied by the cap price.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** the amount to be blocked shall be the number of shares bid multiplied by the cap price
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "For bids at the cut-off price", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 2a37cd19-d9f0-5fb2-aaa5-02c50bc63901

- **Original statement:** The ASBA bidder must undertake that they have read the instructions in the Bid cum Application Form and Red Herring Prospectus and are an eligible ASBA bidder as per the SEBI (Issue of Capital and Disclosure Requirement) Regulation, 2009.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** POLICY_REQUIREMENT
- **Applicability:** The ASBA bidder
- **Required action:** undertake that they have read the instructions in the Bid cum Application Form and Red Herring Prospectus and are an eligible ASBA bidder
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "as per the SEBI (Issue of Capital and Disclosure Requirement) Regulation, 2009", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### b90e6604-741d-5f12-86a5-a357c9ec7ab3

- **Original statement:** The bidder must authorize the SCSB to perform all necessary acts to make an application, including uploading the bid, blocking the specified amount in the bank account, unblocking funds, and transferring funds to the Issuer's account upon instructions from the Registrar after finalization of the basis of allotment.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** The bidder must authorize the SCSB to perform all necessary acts to make an application, including uploading the bid, blocking the specified amount in the bank account, unblocking funds, and transferring funds to the Issuer's account upon instructions from the Registrar after finalization of the basis of allotment.
- **Conditions:** []
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### dcc717dc-4ddd-574b-9bf8-cb7590127aa5

- **Original statement:** The bidder must authorize the Registrar to the Issue to issue instructions to the SCSB to unblock funds in the specified bank account upon finalization of the basis of allotment and to transfer the requisite money to the Issuer's account.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### b45b32aa-5241-5e1d-bc54-f9720cc6c5b8

- **Original statement:** If the amount available in the specified bank account is insufficient, the SCSB shall reject the application.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### 4b90b8f6-f3be-5846-980b-f8dccff63420

- **Original statement:** If the DP ID, Beneficiary, or PAN furnished is incorrect, incomplete, or does not match depository records, the bid shall be rejected, and the Issuer, BRLMs, or SCSB shall not be liable for any losses.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### c298d984-b6de-5fcf-8aa0-80da8bc9225a

- **Original statement:** For bids at the cut-off price, the bidder must authorize the SCSB to make relevant revisions to the bid in the event of an upward price revision.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### 58df0cf9-6c05-53ee-a3ab-5131037ca5f6

- **Original statement:** Bidders must ensure they obtain a Transaction Registration Slip or Order number from the SCSB confirming the upload of their bid, as only bids registered on the electronic bidding system will be considered for allocation.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### 8b6a321b-ffdd-5469-b25a-a32491f5bb1f

- **Original statement:** Non-Institutional Investors must submit a bid for a number of equity shares such that the bid amount exceeds Rs. 100,000.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** Unknown
- **Applicability:** Unknown
- **Required action:** Unknown
- **Conditions:** Unknown
- **Parameters / thresholds:** Unknown
- **Deadline:** Unknown
- **Exceptions:** Unknown
- **Effective date:** Unknown
- **Normalization status:** UNAVAILABLE
- **Comparison blockers:** ["NORMALIZATION_UNAVAILABLE", "NORMALIZATION_UNEXPECTED_ERROR", "UNSUPPORTED_NORMALIZATION"]

### 36130b8f-29d6-59f8-9f88-21ebda53d5f8

- **Original statement:** Retail Individual Investors must submit a bid for a number of equity shares such that the bid amount does not exceed Rs. 100,000.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Retail Individual Investors
- **Required action:** submit a bid for a number of equity shares such that the bid amount does not exceed Rs. 100,000
- **Conditions:** [{"currency": "INR", "field": "bid amount", "operator": "<=", "source_excerpt": "does not exceed Rs. 100,000", "unit": "INR", "value": 100000}]
- **Parameters / thresholds:** [{"currency": "INR", "name": "maximum_bid_amount", "source_excerpt": "Rs. 100,000", "unit": "INR", "value": 100000}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["EXECUTABLE_PROOF_UNAVAILABLE"]

### f569c0fb-12fd-5f0b-8379-b4ceeaf37707

- **Original statement:** Bids must be made in lots of 16 equity shares in multiples of 16 equity shares.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** Make bids in lots of 16 equity shares in multiples of 16 equity shares
- **Conditions:** []
- **Parameters / thresholds:** [{"currency": null, "name": "lot_size", "source_excerpt": "lots of 16 equity shares", "unit": "equity shares", "value": 16}, {"currency": null, "name": "multiple", "source_excerpt": "multiples of 16 equity shares", "unit": "equity shares", "value": 16}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 973cadd7-7bf7-5e6c-88eb-0592e1317aa0

- **Original statement:** The full bid amount must be paid on bidding for all investor categories.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** all investor categories
- **Required action:** The full bid amount must be paid on bidding for all investor categories.
- **Conditions:** [{"currency": null, "field": "investor_category", "operator": "EQUALS", "source_excerpt": "all investor categories", "unit": null, "value": "all"}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 0b1b4a52-032d-5104-9870-ef721bdaf141

- **Original statement:** The issue shall be conducted through a 100% book building process wherein at least 60% of the net issue is available for allocation on a proportionate basis to QIBs, with up to 30% of the QIB portion allocable to anchor investors on a discretionary basis, not less than 10% of the net issue available for allocation on a proportionate basis to non-institutional bidders, and not less than 30% of the net issue available for allocation on a proportionate basis to retail individual bidders, subject to valid bids being received at or above the issue price.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Unknown
- **Required action:** Conduct issue through a 100% book building process with specific allocations for QIBs, anchor investors, non-institutional bidders, and retail individual bidders.
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "subject to valid bids being received at or above the issue price.", "unit": null, "value": null}]
- **Parameters / thresholds:** [{"currency": null, "name": "book building process", "source_excerpt": "100% book building process", "unit": "percent", "value": 100}, {"currency": null, "name": "QIB allocation", "source_excerpt": "at least 60% of the net issue is available for allocation on a proportionate basis to QIBs", "unit": "percent", "value": 60}, {"currency": null, "name": "anchor investor portion", "source_excerpt": "up to 30% of the QIB portion allocable to anchor investors on a discretionary basis", "unit": "percent", "value": 30}, {"currency": null, "name": "non-institutional bidders allocation", "source_excerpt": "not less than 10% of the net issue available for allocation on a proportionate basis to non-institutional bidders", "unit": "percent", "value": 10}, {"currency": null, "name": "retail individual bidders allocation", "source_excerpt": "not less than 30% of the net issue available for allocation on a proportionate basis to retail individual bidders", "unit": "percent", "value": 30}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### dc6a7bb3-18bb-57a4-a3b5-d010b43d5083

- **Original statement:** Investors must ensure their demat accounts are active and not frozen or suspended, and applications shall be rejected if the DP-ID, beneficiary account, and PAN provided in the form are incomplete, incorrect, or do not match with the depository records of NSDL or CDSL.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** APPLICATION_VALIDATION
- **Applicability:** Unknown
- **Required action:** applications shall be rejected
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "if the DP-ID, beneficiary account, and PAN provided in the form are incomplete, incorrect, or do not match with the depository records of NSDL or CDSL", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 8db76354-86d3-5b60-b03e-ab6096412beb

- **Original statement:** Applications shall be rejected if the PAN is not provided in the form or does not match with the depository records of NSDL or CDSL.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** APPLICATION_VALIDATION
- **Applicability:** Unknown
- **Required action:** Applications shall be rejected
- **Conditions:** [{"currency": null, "field": "PAN", "operator": "NOT_PROVIDED", "source_excerpt": "PAN is not provided in the form", "unit": null, "value": null}, {"currency": null, "field": "PAN", "operator": "NOT_EQUALS", "source_excerpt": "does not match with the depository records of NSDL or CDSL", "unit": null, "value": "depository records of NSDL or CDSL"}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 14feab64-c773-525b-8374-bbb004e22c62

- **Original statement:** Retail individual investors and eligible employees applying for a maximum bid not exceeding Rs. 100,000 may bid at the cut-off price, while bidding at the cut-off price is prohibited for QIB and non-institutional investors, and such bids shall be rejected.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** EXECUTABLE_RULE
- **Applicability:** Retail individual investors, eligible employees, QIB, non-institutional investors
- **Required action:** Reject bids at cut-off price for QIB and non-institutional investors
- **Conditions:** [{"currency": null, "field": "investor_type", "operator": "IN", "source_excerpt": "Retail individual investors and eligible employees", "unit": null, "value": "Retail individual investors, eligible employees"}, {"currency": "Rs.", "field": "maximum bid amount", "operator": "<=", "source_excerpt": "applying for a maximum bid not exceeding Rs. 100,000", "unit": "INR", "value": 100000}, {"currency": null, "field": "investor_type", "operator": "IN", "source_excerpt": "QIB and non-institutional investors", "unit": null, "value": "QIB, non-institutional investors"}]
- **Parameters / thresholds:** [{"currency": "Rs.", "name": "maximum bid amount", "source_excerpt": "Rs. 100,000", "unit": "INR", "value": 100000}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION", "EXECUTABLE_PROOF_UNAVAILABLE"]

### 08875409-cc04-564b-81b0-865f459296d2

- **Original statement:** Each bid cum application form must allow the bidder to choose up to three optional prices within the price band and specify the number of equity shares bid for in each option, with the highest amount of the three options blocked in the specified account, and for bids at cut-off, the amount blocked shall be at the top end of the price band.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** Each bid cum application form must allow the bidder to choose up to three optional prices within the price band and specify the number of equity shares bid for in each option, with the highest amount of the three options blocked in the specified account, and for bids at cut-off, the amount blocked shall be at the top end of the price band.
- **Conditions:** []
- **Parameters / thresholds:** [{"currency": null, "name": "max_optional_prices", "source_excerpt": "up to three optional prices", "unit": null, "value": 3}]
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### 56e0b3e9-a53d-58b2-85f6-3566408a186b

- **Original statement:** Investors must provide the account number from which the bid amount is authorized to be blocked, the bid amount, and the bank and branch name, and applications shall be rejected if there is insufficient balance in the account mentioned.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** APPLICATION_VALIDATION
- **Applicability:** Unknown
- **Required action:** Investors must provide the account number from which the bid amount is authorized to be blocked, the bid amount, and the bank and branch name, and applications shall be rejected if there is insufficient balance in the account mentioned.
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "if there is insufficient balance in the account mentioned", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

### e9ac8218-0d34-5832-a870-8d1d26581c5c

- **Original statement:** Bidders who wish to revise their bid must use the bid revision form in terms of the red herring prospectus, provide details of the original bid and the revised bid in the form, and if additional bid amount is due based on the revision, the SCSB will block the additional amount at the time of revision.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Bidders who wish to revise their bid
- **Required action:** use the bid revision form in terms of the red herring prospectus, provide details of the original bid and the revised bid in the form, and if additional bid amount is due based on the revision, the SCSB will block the additional amount at the time of revision.
- **Conditions:** [{"currency": null, "field": "bid amount due based on the revision", "operator": "GREATER_THAN", "source_excerpt": "if additional bid amount is due based on the revision", "unit": null, "value": 0}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 7eadcab1-d13d-59c7-933b-e11fd43a400b

- **Original statement:** If the revised bid amount is less than the bid amount blocked based on the original bid, the balance will be unblocked after the allotment is made.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** the balance will be unblocked after the allotment is made
- **Conditions:** [{"currency": null, "field": "revised bid amount", "operator": "<", "source_excerpt": "If the revised bid amount is less than the bid amount blocked based on the original bid", "unit": null, "value": "bid amount blocked based on the original bid"}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["RETRIEVAL_COMPLETENESS_UNPROVEN"]

### 5f46c25b-02af-5a29-9b57-d436cfa943c9

- **Original statement:** Only bids registered on the electronic bidding system will be considered for allocation, and investors must ensure they receive a transaction registration slip or order number confirming the upload of their bid from the SCSB.
- **Source citation:** Not provided in v3 artifact
- **Normalized domain:** Unknown
- **Requirement type:** OPERATIONAL_CONTROL
- **Applicability:** Unknown
- **Required action:** investors must ensure they receive a transaction registration slip or order number confirming the upload of their bid from the SCSB
- **Conditions:** [{"currency": null, "field": null, "operator": null, "source_excerpt": "Only bids registered on the electronic bidding system will be considered for allocation", "unit": null, "value": null}]
- **Parameters / thresholds:** []
- **Deadline:** Unknown
- **Exceptions:** []
- **Effective date:** Unknown
- **Normalization status:** COMPLETE
- **Comparison blockers:** ["UNSUPPORTED_NORMALIZATION"]

## Coverage design and safety gates

- Seed reusable fictional securities, ASBA, investor-onboarding, funding, disclosure and securitisation sources with stable policy/control relationships. Do not create a policy for every RIA obligation.
- A structured assertion may prove FULL only with matching material concept, entity, operation, value, action, scope, exceptions and active version. PARTIAL needs at least one shared material concept plus a deterministic gap.
- External legal references, unstructured numeric formulas, unsupported executable behavior and ambiguous conditions remain HUMAN_REVIEW. Source similarity alone is never a match.
- A NEW decision requires a reconciled declared synthetic scope for the actual requirement type and domain. Completeness of fictional sources does not prove completeness of a real bank repository.
- The real RIA files and their SHA-256 values above are a regression guard. Controlled RIA-shaped development fixtures may be added separately for FULL/PARTIAL/NEW/HUMAN_REVIEW proof.
