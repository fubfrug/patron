# TEC, ActBlue, and Square: research findings

Researched 2026-12-02 from primary sources. The TEC raises its dollar thresholds every January 1, so check the figures below against the current year's instructions before you rely on them. Local copies of the sources are in [sources/](./sources/).

## Texas Ethics Commission (county executive committee)

### Which form and when

| Item | Finding |
|---|---|
| Form | Form CEC. A committee on the monthly schedule files Form MCEC instead, due the 5th of each month. |
| CEC due dates | Semiannual (Jan 15, Jul 15), 30-day and 8-day pre-election, runoff, and final reports. |
| When filing starts | After the committee accepts or spends more than $41,460 in a calendar year (2026). |
| Electronic filing | Required. The exemption: no computer records, and no more than $34,890 a year in contributions and in expenditures (2026). |

Sources: [CEC instructions](https://www.ethics.texas.gov/wp-content/uploads/2026/09/CEC_ins26.pdf), [MCEC instructions](https://www.ethics.texas.gov/wp-content/uploads/2026/09/MCEC_ins26.pdf), [party guide](https://www.ethics.texas.gov/wp-content/uploads/2025/07/party_guide.pdf).

### What Schedule A1 must show

Schedule A1 lists monetary contributions. Each entry shows:

- the date the contribution was accepted
- the contributor's full name and address
- the amount
- the out-of-state PAC flag
- the contributor's principal occupation or job title, which is **required**

The employer is **optional** on Form CEC.

When an entry must be itemized:

- Itemize every contribution from a person whose total for the period is over $110.
- Itemize **every electronic contribution, whatever the amount.** This includes ActBlue and Square.
- A committee holding under $33,170 may use $230 instead of $110. Electronic contributions still must be itemized.

### Corporate and labor money and cash

- Corporate and labor contributions never go on Schedule A1. Other entity types are covered too; see the CEC instructions for the full list.
- A party may accept corporate or labor money only for overhead or for running a primary or convention.
- That money must stay in a separate account.
- The party may not accept corporate or labor money from 60 days before a general election through election day.
- The chair reports corporate and labor money on Form PTY-CORP.
- **Unconfirmed:** no cash cap was found for county executive committees. Election Code §253.033 caps cash at $100 per period, but it names only candidates, officeholders, and specific-purpose committees. Confirm with counsel.

### TEC import file

The TEC filing software imports a CSV file. The spec is the [Campaign Finance Import Guide](https://www.ethics.texas.gov/filers/state/verify/campaign-finance/), revised 06/11/2026. That page also has a template and an online verifier. Local copies: [import.pdf](./sources/import.pdf) and [Contribs.csv](./sources/Contribs.csv).

Contribution record fields, in order:

```text
Rec_Type, Sched_Type, Item_ID, Entity_Cd, Ctrib_NamL, Ctrib_NamF, Ctrib_NamT, Ctrib_NamS,
Ctrib_Adr1, Ctrib_Adr2, Ctrib_City, Ctrib_StCd, Ctrib_ZIP4, Ctrib_CtryCd, OS_PAC_CB,
OS_PAC_FEC, Ctrib_Date (yyyymmdd), Ctrib_Amt, Ctrib_Dscr, Employer, Occup, Job_Title,
Spous_Law, Parent1, Parent2
```

Format rules:

- Every record includes all its trailing commas.
- No quote characters inside the data.
- The first two fields are not quoted.
- A header line starts with `#`.

## ActBlue

ActBlue says to treat its CSVs, not its webhooks, as the source of truth for compliance.

### Webhooks

| Item | Detail |
|---|---|
| Event types | Donation, refund, and recurring cancellation. Each has its own webhook. |
| Format | HTTPS POST with a JSON body, one notification per line item |
| Authentication | HTTP Basic Auth, with credentials that you choose |
| Unique ID | `lineitemId`. `contribution.orderNumber` is the order. `uniqueIdentifier` and `paymentId` are deprecated. |
| Retries | 10 retries on a 3xx or 5xx response. No retry on a 4xx response. |

Source: [ActBlue custom integrations](https://secure.actblue.com/docs/custom_integrations).

### CSV API

1. POST `https://secure.actblue.com/api/v1/csvs` with `csv_type`, `date_range_start`, and `date_range_end`. Use Basic Auth with the client UUID and secret. The response is `202` with an `id`.
2. Poll GET `/api/v1/csvs/<id>` until `status` is `complete`.
3. Download the file from `download_url` within 10 minutes. Send no auth header.

Report types: `paid_contributions`, `refunded_contributions`, `cancelled_recurring_contributions`, and `managed_form_contributions`.

Limits: 10 create requests per minute. A `429` response means wait 10 minutes.

Source: [ActBlue CSV API](https://secure.actblue.com/docs/csv_api).

### Donor fields

| Source | Fields |
|---|---|
| Webhook and CSV | Name, address, email, phone, employer, occupation |
| Webhook only | `recurringPeriod` and `lineitems[].sequence` (counts from 0) |
| CSV only | Donor ID, address line 2, and recurrence number (1 for a one-time gift) |

Donors may withhold their email and phone on a form that your committee does not manage.

## Square

- **Buyer identity is unreliable for tap payments.** The Payment object has `buyer_email_address`, `billing_address`, `customer_id`, and `cardholder_name`. Square does not promise any of them for card-present payments. Collect the donor's details at the table.
- **Authentication:** a single organization can use a personal access token on its own account. Reading another seller's payments needs OAuth with `PAYMENTS_READ`. OAuth tokens expire after 30 days.

Sources: [Payment object](https://developer.squareup.com/reference/square/objects/Payment), [Customers API](https://developer.squareup.com/docs/customers-api/what-it-does), [access tokens](https://developer.squareup.com/docs/build-basics/access-tokens).
