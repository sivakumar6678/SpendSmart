import PropTypes from 'prop-types';
import { useMemo, useState } from 'react';
import { Button, TextField, InputAdornment, Chip } from '@mui/material';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AccountBalanceWalletOutlined, ArrowForward, AutoAwesomeOutlined, CheckCircleOutline,
  ReceiptLongOutlined, SavingsOutlined, SecurityOutlined, TrendingUpOutlined, SearchOutlined,
} from '@mui/icons-material';

const lessons = [
  {
    path: 'overview', title: 'Overview dashboard', group: 'Getting started',
    summary: 'Use the overview as your daily financial control panel.',
    detail: 'The overview shows the month’s income, expenses, net movement, upcoming commitments and available balance. Available balance excludes savings accounts and pocket reservations, so it represents cash you can actually spend.',
    steps: ['Choose or confirm the month.', 'Compare income with expenses.', 'Review available balance and upcoming obligations.', 'Open a detail card for transactions behind the number.'],
    remember: 'Opening funds are included; savings and reserved pockets are not.',
  },
  {
    path: 'accounts', title: 'Create and manage accounts', group: 'Money and accounts',
    summary: 'Represent every bank, cash balance or wallet separately.',
    detail: 'An account is a place where money is held. Add a bank, cash or wallet once, with a descriptive name and an opening balance at the point where you begin tracking. The opening balance is not a recurring income or expense.',
    steps: ['Open Accounts and choose Add account or Add bank.', 'Enter a unique name and select its kind.', 'Set the opening balance to match your real statement or wallet.', 'Choose Activity to review movements. Open the three-dot menu to edit or delete an account.'],
    remember: 'Do not create a second account for the same money.',
  },
  {
    path: 'accounts', view: 'transfers', title: 'Transfers between accounts', group: 'Money and accounts',
    summary: 'Move money you own without creating income or spending.',
    detail: 'Use Transfer when funds move between two of your own accounts, such as bank to cash or wallet to bank. Both sides remain linked: the source decreases and the destination increases.',
    steps: ['Choose Transfer on Accounts.', 'Select a different source and destination.', 'Enter the exact amount and date.', 'Check both accounts in Activity after saving.'],
    remember: 'Transfers never count as income or expenses.',
  },
  {
    path: 'accounts', view: 'pockets', title: 'Savings pockets', group: 'Money and accounts',
    summary: 'Reserve part of an account for a purpose without moving the cash.',
    detail: 'Pockets are virtual earmarks inside an account. A rent pocket or emergency pocket reduces available spending while keeping the actual money in the linked account.',
    steps: ['Open Accounts and choose Add pocket.', 'Select the account that holds the money.', 'Name the pocket and enter the reserved amount.', 'Review or release the pocket when the reservation is no longer needed.'],
    remember: 'A pocket is not a separate bank balance.',
  },
  {
    path: 'accounts', view: 'adjustments', title: 'Account reconciliation and adjustments', group: 'Money and accounts',
    summary: 'Correct a real difference between SpendSmart and a statement.',
    detail: 'First edit or delete the wrong transaction when possible. Use Adjust only for a genuine unexplained statement difference. The signed amount is added to or subtracted from the account and must include a reason.',
    steps: ['Open the account and choose Activity or Adjust.', 'Compare dates, amounts and account names.', 'Correct the original entry if it is wrong.', 'For a remaining difference, enter a signed adjustment and reason.'],
    remember: 'Repeating adjustments does not fix a mistake consistently.',
  },
  {
    path: 'accounts', view: 'cards', title: 'Credit cards and pay later', group: 'Money and accounts',
    summary: 'Track card spending, limits, statements and settlements.',
    detail: 'A card charge is an expense and a liability. Add a fee separately, review the statement cycle, then pay the card from a funding account. A card payment reduces debt and bank cash but is not another expense.',
    steps: ['Add the card or pay-later account and its dates and limit.', 'Use Charge or Fee when money is spent on the card.', 'Open Statement to review the cycle and outstanding amount.', 'Use Pay to settle now, or Plan bill to schedule a reminder. Record the payment once when you pay.'],
    remember: 'Never enter a card payment as an expense too.',
  },
  {
    path: 'accounts', view: 'loans', title: 'Loans and repayments', group: 'Money and accounts',
    summary: 'Track borrowed or lent principal and interest separately.',
    detail: 'Loans track an outstanding principal, linked account and due date. Recording principal received or given changes cash and debt, not ordinary income or spending. Repayment interest is the financial charge; principal remains a debt movement.',
    steps: ['Choose borrowed or lent and enter the principal.', 'Link the account that receives or sends the cash.', 'Set the rate, EMI and next due date when known.', 'Use Repay and review principal and interest separately.'],
    remember: 'A repayment is not an ordinary expense in its principal portion.',
  },
  {
    path: 'income', title: 'Record income', group: 'Transactions',
    summary: 'Enter received money only when it actually arrives.',
    detail: 'An income entry needs a source, date, amount and receiving account. Use consistent source names and optional tags or notes to make later searches and project reports reliable.',
    steps: ['Open Income and choose Add or New transaction.', 'Enter the source, date and exact amount.', 'Select the account that received the money.', 'Add a tag or note, review and save.'],
    remember: 'An invoice or promise is not income until it is received.',
  },
  {
    path: 'expenses', title: 'Record expenses', group: 'Transactions',
    summary: 'Capture purchases against the account or card that paid.',
    detail: 'An expense needs the category, date, amount and payment account or card. Consistent categories and optional tags make reports trustworthy. Keep notes for receipts and project references.',
    steps: ['Open Expenses or use New transaction.', 'Enter the exact amount and date.', 'Choose a category and paying account or card.', 'Add tags or a receipt note, review and save.'],
    remember: 'Card payments and loan principal are not duplicate expenses.',
  },
  {
    path: 'expenses', title: 'Refunds and corrections', group: 'Transactions',
    summary: 'Undo a return or correct financial data safely.',
    detail: 'Use Refund for a genuine purchase return; it reduces the original spending impact. Use Edit or Adjustment for a wrong entry or genuine balance difference. Review the change history if you need to trace or undo a mutation.',
    steps: ['Find the original expense or account entry.', 'Use Refund for a return or Edit for a field mistake.', 'Use Adjustment only for an unexplained balance difference.', 'Review the recent-change entry and its result.'],
    remember: 'Do not enter a refund as new income.',
  },
  {
    path: 'history', title: 'Transaction history and filters', group: 'Transactions',
    summary: 'Search, reconcile and inspect every recorded movement.',
    detail: 'History combines income, expenses, refunds, transfers, adjustments and interest. Filter by text, type, account, category or source, payment method, tag and date. Open a linked entry to inspect or edit it.',
    steps: ['Choose the transaction type or date range.', 'Filter by account, category, source or tag.', 'Open a matching row to see details.', 'Use exact filters when reconciling a statement.'],
    remember: 'Clear filters before concluding that an entry is missing.',
  },
  {
    path: 'history', title: 'Change history and undo', group: 'Transactions',
    summary: 'Review mutations and undo supported operations safely.',
    detail: 'Recent changes records create, edit, delete and undo actions. Undo uses an audit-safe compensation where possible. Linked or permanently allocated records may be rejected instead of silently changed.',
    steps: ['Open Recent changes below the history results.', 'Review the kind, affected label and amount.', 'Choose Undo only if the operation is still reversible.', 'Check the new result and rejection message.'],
    remember: 'Hide removes a change from your view; it does not undo it.',
  },
  {
    path: 'allocation', title: 'Income allocation', group: 'Planning',
    summary: 'Split received income into plans or reusable allocations.',
    detail: 'Allocation divides an income entry into savings, budgets or approved destinations. Preview every amount before approval and never approve a split you cannot verify.',
    steps: ['Choose an income entry and Allocate.', 'Create a one-off split or reusable template.', 'Preview destinations and exact amounts.', 'Approve only after checking account capacity and totals.'],
    remember: 'Allocation does not replace the original received income.',
  },
  {
    path: 'schedules', title: 'Recurring entries', group: 'Planning',
    summary: 'Automate the reminder process for repeat income and bills.',
    detail: 'Schedules define a starting date and frequency for recurring entries. Due occurrences must be recorded or skipped deliberately. Pausing a schedule stops future prompts without deleting the history.',
    steps: ['Set the title, type, amount and frequency.', 'Choose the start date and linked account or category.', 'Review due occurrences in the schedule list.', 'Record or skip each occurrence, or pause the schedule.'],
    remember: 'A reminder is not automatically the same as a real payment.',
  },
  {
    path: 'planned', title: 'Planned expenses and calendar', group: 'Planning',
    summary: 'Record expected purchases before they happen.',
    detail: 'A plan describes an upcoming expense and stays separate from actual spending. The calendar and list show due plans. Confirm the plan once payment occurs or cancel it if it will not happen.',
    steps: ['Create a planned expense with date and amount.', 'Review it on the financial calendar.', 'Confirm a purchase once, or choose Record payment for a linked card bill.', 'Cancel plans that are no longer valid.'],
    remember: 'A reminder moves no money. Record the payment after you pay the lender.',
  },
  {
    path: 'budgets', title: 'Budgets and rollover', group: 'Planning',
    summary: 'Set category spending limits for a real period.',
    detail: 'Budgets compare spending against an effective limit. SpendSmart supports monthly, custom and other configured period types. Rollover creates the next period from the selected budget only after reviewing the limit.',
    steps: ['Choose a period and category limit.', 'Select optional account or subcategory scope.', 'Track spent and remaining amounts in the month view.', 'Use rollover only when the next-period limit should continue.'],
    remember: 'A budget is a limit; it does not reserve account cash.',
  },
  {
    path: 'goals', title: 'Savings goals', group: 'Planning',
    summary: 'Set targets and track progress toward a goal.',
    detail: 'Goals describe a savings target and optional date. Progress should be matched against real savings accounts or pockets. The goal page can hide or reveal savings totals for this visit.',
    steps: ['Create the goal and target amount.', 'Choose a target date and name.', 'Review progress and update the actual saved amount.', 'Check Accounts for the real savings location.'],
    remember: 'A goal does not move money automatically.',
  },
  {
    path: 'goals', title: 'Emergency fund coverage', group: 'Planning',
    summary: 'Estimate how many months essential spending is covered.',
    detail: 'Coverage compares essential spending averaged over recent complete months with actual emergency savings in goals, savings accounts and pockets. It is a read-only estimate, not a transfer or spending action.',
    steps: ['Choose 3, 6, 9 or 12 target months.', 'Review essential monthly spend and target amount.', 'Compare current emergency savings and the gap.', 'Open Accounts or Goals to build the real reserve.'],
    remember: 'The calculator never changes balances.',
  },
  {
    path: 'categories', title: 'Categories and tags', group: 'Review',
    summary: 'Keep transaction labels consistent for meaningful reports.',
    detail: 'Categories group spending and income. Subcategories and exact tags add detail for projects or receipts. Category views compare month totals and let you drill into matching transactions.',
    steps: ['Choose a month and category breakdown.', 'Compare income or expense totals.', 'Open a category or subcategory drill-down.', 'Review the matching transactions and label consistently.'],
    remember: 'Changing labels can change every report that uses them.',
  },
  {
    path: 'reports', title: 'Monthly reports and CSV exports', group: 'Review',
    summary: 'Close a month by comparing totals with receipts.',
    detail: 'Reports summarize income, expenses and payment methods for a selected month. Review totals and category detail, then export the relevant domain CSV only from a trusted device.',
    steps: ['Select the month being reviewed.', 'Check totals and payment methods.', 'Open suspect category or source totals.', 'Download the CSV and store it privately.'],
    remember: 'Exports may contain personal financial data.',
  },
  {
    path: 'analytics', title: 'Analytics periods and comparisons', group: 'Review',
    summary: 'Compare actual results across exact reporting periods.',
    detail: 'Analytics supports daily, weekly, monthly, quarterly, yearly, salary-cycle and custom ranges. It can compare a period with the previous equal window and show category or source breakdowns.',
    steps: ['Choose a preset or custom start and end date.', 'Refresh the selected period.', 'Enable previous-period comparison if needed.', 'Open breakdown rows to inspect matching history.'],
    remember: 'Incomplete periods and unequal custom ranges are partial results.',
  },
  {
    path: 'analytics', title: 'Wallets, debt, savings and exports', group: 'Review',
    summary: 'Add financial context to performance analytics.',
    detail: 'Analytics can show wallet balances, debt and net-worth snapshots. Savings remain masked until explicitly included. Widget visibility is stored in this browser, and domain CSV exports honor the savings setting.',
    steps: ['Review period-end debt and net-worth figures.', 'Enable savings only if you are authorized to view it.', 'Hide widgets you do not need.', 'Choose the exact domain CSV before downloading.'],
    remember: 'A live current snapshot differs from a period-end snapshot.',
  },
  {
    path: 'insights', title: 'Forecasts and safe-to-spend', group: 'Review',
    summary: 'Estimate month-end results and upcoming capacity.',
    detail: 'Forecasts use recorded history and assumptions. Safe-to-spend subtracts upcoming obligations and essential reserves from available money. Results are estimates and may be partial when data is missing.',
    steps: ['Review forecast assumptions and insufficient-data notices.', 'Check safe-to-spend and its horizon.', 'Inspect upcoming obligations.', 'Add missing bills or plans before relying on the estimate.'],
    remember: 'Forecasts never create transactions or reservations.',
  },
  {
    path: 'insights', title: 'Health score and affordability simulator', group: 'Review',
    summary: 'Understand a financial health summary and test a what-if purchase.',
    detail: 'The health score explains factor points only when enough data exists. The affordability simulator estimates whether a hypothetical amount fits a selected account without posting the purchase.',
    steps: ['Review health factors and their explanations.', 'Choose a funding account for a what-if purchase.', 'Enter a hypothetical amount and simulate.', 'Read the result as an estimate, not a commitment.'],
    remember: 'A simulation never changes financial records.',
  },
  {
    path: 'achievements', title: 'Achievements', group: 'Review',
    summary: 'See milestones based on completed financial activity.',
    detail: 'Achievements summarize qualifying habits such as tracking, budgeting or saving. Progress depends on the underlying records, not on a promise or future plan.',
    steps: ['Review the milestone and current status.', 'Open related budgets or goals for supporting figures.', 'Continue recording real transactions and plans.', 'Recheck after the next update.'],
    remember: 'Achievement labels are not financial advice.',
  },
  {
    path: 'notifications', title: 'Notifications', group: 'Review',
    summary: 'Review alerts and clear only the ones you have handled.',
    detail: 'Notifications can point to budgets, plans or other workspace events. Open unread items, check their source, then mark the alert read only after the underlying task is understood.',
    steps: ['Open the notifications page or bell.', 'Filter unread alerts when needed.', 'Open the linked budget or entry.', 'Mark the alert read after review.'],
    remember: 'Marking read does not resolve an overdue financial task.',
  },
  {
    path: 'settings', title: 'Workspace settings', group: 'Account and privacy',
    summary: 'Enable optional pages and configure personal preferences.',
    detail: 'Optional pages are switches for this browser. Your records remain available; turning a page off only hides it from navigation. Server preferences include theme, display currency label, salary day and privacy mode.',
    steps: ['Open Settings and review optional pages.', 'Enable only the features you use.', 'Choose theme and salary cycle when needed.', 'Enable privacy mode for public or shared screens.'],
    remember: 'Browser page switches are separate from server preferences.',
  },
  {
    path: 'settings', title: 'Install SpendSmart', group: 'Account and privacy',
    summary: 'Keep SpendSmart on your home screen.',
    detail: 'The installed app opens in its own window. Financial data requires a connection. Pending income and expenses stay on the original device until synchronized.',
    steps: ['Open Settings → Preferences.', 'Choose Install App.', 'Accept the installation prompt or follow the browser instructions.', 'Open the new icon and sign in.'],
    remember: 'Review pending entries before clearing browser data.',
  },
  {
    path: 'settings', title: 'Sessions and balance PIN', group: 'Account and privacy',
    summary: 'Protect account access and local browser use.',
    detail: 'Review active sessions and revoke unfamiliar devices. A separate PIN protects your financial workspace after login. Switch away to lock immediately.',
    steps: ['Review this session and other active sessions.', 'Revoke unfamiliar or stale sessions.', 'In Settings → Security, enter your password and choose a 6–12 digit PIN.', 'Choose a timeout. Use Forgot PIN with your account password to reset it.'],
    remember: 'Always sign out on a device you do not control.',
  },
  {
    path: 'settings', title: 'Backup and restore', group: 'Account and privacy',
    summary: 'Download a private copy and restore only after review.',
    detail: 'A JSON backup contains your financial workspace data. Download it before restoring. Restore validates and replaces the matching records while preserving sign-in; never restore an old backup over recent work.',
    steps: ['Choose Download backup (JSON).', 'Store the downloaded file privately.', 'Choose the backup file only when recovery is intentional.', 'Confirm and wait for the workspace refresh.'],
    remember: 'Restoring replaces current records; it is not a merge.',
  },
  {
    path: 'settings', title: 'CSV import', group: 'Account and privacy',
    summary: 'Bring existing income or expenses into SpendSmart safely.',
    detail: 'CSV import supports date, kind, category, amount, payment method, notes and account name. Preview reports new rows, duplicates and errors. Nothing is written until you confirm new rows.',
    steps: ['Prepare a CSV with the documented columns.', 'Choose the file and preview it.', 'Review each duplicate or error.', 'Confirm only the new rows you want to import.'],
    remember: 'Previewing an import does not create records.',
  },
  {
    path: 'settings', title: 'Offline queue and sync', group: 'Account and privacy',
    summary: 'Keep supported entries safe until the connection returns.',
    detail: 'SpendSmart can queue supported transactions while offline. After reconnecting, open Sync status and review pending or rejected entries. Queue items use replay identities to avoid accidental duplicates.',
    steps: ['Make the entry while offline.', 'Check Sync status for pending work.', 'Reconnect and use the available sync action.', 'Resolve rejected entries instead of clearing or re-entering them.'],
    remember: 'Do not clear browser data while records remain queued.',
  },
  {
    path: 'profile', title: 'Profile', group: 'Account and privacy',
    summary: 'Review account details and available financial context.',
    detail: 'The profile shows the signed-in user and profile controls. Edit only personal details here. Use Accounts to investigate a missing or unexpected balance.',
    steps: ['Open Profile.', 'Review current user details.', 'Choose Edit to change permitted fields.', 'Save and verify the profile page.'],
    remember: 'Profile changes do not change opening balances.',
  },
  {
    path: 'logout', title: 'Sign out', group: 'Account and privacy',
    summary: 'End the current authenticated session safely.',
    detail: 'Before signing out, review pending offline entries and unsaved dialogs. Sign out ends this browser session; it does not delete financial records.',
    steps: ['Review pending changes.', 'Open Sign out.', 'Confirm the action.', 'Wait for the login page before closing the device.'],
    remember: 'Sign out does not replace PIN or session revocation.',
  },
];

const collections = [
  { title: 'Track money', body: 'Accounts, income, expenses, transfers and cards', icon: AccountBalanceWalletOutlined, topic: 'accounts', tone: 'lavender' },
  { title: 'Plan ahead', body: 'Budgets, schedules, goals and allocation', icon: SavingsOutlined, topic: 'budgets', tone: 'blue' },
  { title: 'Review results', body: 'Reports, analytics, insights and categories', icon: TrendingUpOutlined, topic: 'analytics', tone: 'peach' },
  { title: 'Protect data', body: 'Privacy, backups, import, PIN and sessions', icon: SecurityOutlined, topic: 'settings', tone: 'yellow' },
];

function LessonSteps({ lesson }) {
  return (
    <ol className="tutorial-steps" aria-label={lesson.title + ' steps'}>
      {lesson.steps.map((step, index) => (
        <li key={step}>
          <span className="tutorial-step-number">{index + 1}</span>
          <span>{step}</span>
          {index < lesson.steps.length - 1 && <ArrowForward className="tutorial-step-arrow" aria-hidden="true" fontSize="small" />}
        </li>
      ))}
    </ol>
  );
}
LessonSteps.propTypes = { lesson: PropTypes.shape({ title: PropTypes.string.isRequired, steps: PropTypes.arrayOf(PropTypes.string).isRequired }).isRequired };

export default function Tutorial({ features }) {
  const [params] = useSearchParams();
  const topic = params.get('topic');
  const [query, setQuery] = useState('');
  const [selectedTitle, setSelectedTitle] = useState('');

  const related = useMemo(() => topic ? lessons.filter(item => item.path === topic) : [], [topic]);
  const visibleLessons = useMemo(() => {
    const source = related.length ? related : lessons;
    const needle = query.trim().toLowerCase();
    if (!needle) return source;
    return source.filter(item => [item.title, item.summary, item.detail, item.group, item.path, item.remember, ...item.steps]
      .join(' ').toLowerCase().includes(needle));
  }, [query, related]);

  const selected = visibleLessons.find(item => item.title === selectedTitle) || visibleLessons[0];

  return <div className="tutorial-page">
    <header className="tutorial-page-header">
      <div>
        <span className="tutorial-kicker">GUIDES & WORKFLOWS</span>
        <h1>{related.length ? 'Tutorial for ' + related[0].title : 'Learn SpendSmart'}</h1>
        <p>{related.length ? 'A focused guide for this workspace section.' : 'Short, practical guides for recording, planning and protecting your money.'}</p>
      </div>
      {related.length > 0 && <Button component={Link} to="/dashboard/tutorial" variant="outlined">View all guides</Button>}
    </header>

    {!related.length && (
      <section className="tutorial-topic-grid" aria-label="Tutorial collections">
        {collections.map(({ title, body, icon: Icon, topic: collectionTopic, tone }) =>
          <Link key={title} className={'tutorial-topic-card ' + tone} to={'/dashboard/tutorial?topic=' + collectionTopic}>
            <span className="tutorial-topic-icon"><Icon aria-hidden="true" /></span>
            <span><strong>{title}</strong><small>{body}</small></span>
            <ArrowForward aria-hidden="true" fontSize="small" />
          </Link>)}
      </section>
    )}

    <section className="tutorial-workspace">
      <aside className="tutorial-sidebar">
        <div className="tutorial-sidebar-heading">
          <span>GUIDE LIBRARY</span>
          <Chip size="small" label={`${visibleLessons.length} topics`} />
        </div>
        <TextField
          className="tutorial-search"
          size="small"
          placeholder="Search tutorials"
          value={query}
          onChange={event => setQuery(event.target.value)}
          InputProps={{ startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> }}
        />
        <nav className="tutorial-index" aria-label="Tutorial topics">
          {visibleLessons.map(item => (
            <button
              type="button"
              key={item.title}
              className={selected?.title === item.title ? 'active' : ''}
              onClick={() => setSelectedTitle(item.title)}
            >
              <span>{item.group}</span>
              <strong>{item.title}</strong>
            </button>
          ))}
          {!visibleLessons.length && <p className="tutorial-no-results">No guides match “{query}”.</p>}
        </nav>
      </aside>

      {selected ? (
        <article className="tutorial-reader">
          <div className="tutorial-reader-heading">
            <span className="tutorial-group">{selected.group}</span>
            <h2>{selected.title}</h2>
            <p className="tutorial-summary">{selected.summary}</p>
          </div>
          <p className="tutorial-detail">{selected.detail}</p>
          <div className="tutorial-step-heading"><span>WORK THROUGH IT</span><strong>{selected.steps.length} steps</strong></div>
          <LessonSteps lesson={selected} />
          <aside className="tutorial-reminder"><CheckCircleOutline fontSize="small" aria-hidden="true" /><span><strong>Remember:</strong> {selected.remember}</span></aside>
          <Button component={Link} variant="contained" to={features[selected.path] === false ? '/dashboard/settings' :
            selected.path === 'overview' ? '/dashboard' : '/dashboard/' + selected.path + (selected.view ? '?view=' + selected.view : '')}>
            {features[selected.path] === false ? 'Enable in Settings' : 'Open ' + (selected.path === 'accounts' ? 'Accounts' : selected.path === 'settings' ? 'Settings' : selected.title)}
          </Button>
        </article>
      ) : <article className="tutorial-reader tutorial-reader-empty"><h2>Choose a guide</h2><p>Select a topic from the library to begin.</p></article>}
    </section>

    {!related.length && (
      <section className="ledger-panel tutorial-example">
        <div className="tutorial-example-heading">
          <div><span className="tutorial-kicker">WORKED EXAMPLE</span><h2>A week in a small business</h2></div>
          <AutoAwesomeOutlined aria-hidden="true" />
        </div>
        <p>Start with ₹10,000 in the bank. Record ₹5,000 from a client and ₹2,000 for supplies in that account. Reserve ₹3,000 in a pocket for rent.</p>
        <div className="tutorial-flow" aria-label="Example money flow">
          <div><AccountBalanceWalletOutlined aria-hidden="true" /><span>Opening balance<strong>₹10,000</strong></span></div>
          <ArrowForward className="tutorial-flow-arrow" aria-hidden="true" />
          <div><ReceiptLongOutlined aria-hidden="true" /><span>Client payment<strong>+₹5,000</strong></span></div>
          <ArrowForward className="tutorial-flow-arrow" aria-hidden="true" />
          <div><ReceiptLongOutlined aria-hidden="true" /><span>Supplies<strong>−₹2,000</strong></span></div>
          <ArrowForward className="tutorial-flow-arrow" aria-hidden="true" />
          <div><CheckCircleOutline aria-hidden="true" /><span>Reserved for rent<strong>₹3,000</strong></span></div>
        </div>
        <dl><div><dt>Income less expenses</dt><dd>+₹3,000</dd></div><div><dt>Bank balance</dt><dd>₹13,000</dd></div><div><dt>Available to spend</dt><dd>₹10,000</dd></div></dl>
        <p>The rent money stays in the bank until you pay it. This example adds nothing to your records.</p>
      </section>
    )}
  </div>;
}

Tutorial.propTypes = { features: PropTypes.object.isRequired };
