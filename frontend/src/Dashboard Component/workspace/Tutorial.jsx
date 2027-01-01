import PropTypes from 'prop-types';
import { Button } from '@mui/material';
import { Link, useSearchParams } from 'react-router-dom';
import RecordList from './RecordList';

const lessons = [
  ['overview', 'Overview', 'Daily routine', 'Check the month’s surplus or deficit to see how earnings compare with expenses. Check available balance separately before you spend. It includes opening funds and excludes savings accounts and pocket reservations.'],
  ['accounts', 'Accounts', 'Daily routine', 'Add each bank, cash balance or wallet once. Enter the balance just before your first recorded transaction. Open Activity to reconcile the account. Correct an incorrect entry first. For a genuine difference, use Adjust with a signed amount and a reason.'],
  ['income', 'Income', 'Daily routine', 'When a client pays, enter the source, date, amount and receiving account. Use the same source name on repeat payments. Filter by account or tag to check what you received for a project.'],
  ['expenses', 'Expenses', 'Daily routine', 'Choose the paying account and a consistent category for each purchase. Add a project tag or receipt reference in your notes. For a returned purchase use the refund option so the return reduces spending.'],
  ['history', 'Transactions', 'Daily routine', 'Filter by account and date to reconcile your statement. Check both sides of transfers. In Recent changes, review the affected entry before using Undo. Hide only removes the change from your view.'],
  ['accounts', 'Transfers and savings pockets', 'Managing cash', 'Use Transfer when moving money between your own accounts. Add a pocket to reserve money for a future payment without moving it. Release the reservation before using that cash.'],
  ['accounts', 'Credit cards', 'Managing cash', 'Use Charge for a purchase, Fee for additional charges and Statement to review the card and EMI plans. Use Pay from the paying account to reduce debt. Entering the payment as another purchase would count the expense twice.'],
  ['accounts', 'Loans', 'Managing cash', 'Choose the borrowing or lending direction and the linked account. Check the outstanding principal and due date. Use Repay for a payment and check the interest separately. Principal changes cash and debt without counting as ordinary spending.'],
  ['allocation', 'Income allocation', 'Planning', 'Choose a received income and select Allocate. Try a one-off split or a reusable template. Preview the amounts, check the destinations and approve only the plan you intend to apply.'],
  ['schedules', 'Recurring entries', 'Planning', 'Set up repeat bills or income with a start date and frequency. Check due items before recording a separate entry. Record or skip an occurrence when prompted, and pause the schedule when the agreement ends.'],
  ['planned', 'Planned expenses and calendar', 'Planning', 'Add a future purchase with its expected date and amount. Check the financial calendar against upcoming receipts. Confirm the plan once the purchase happens or cancel it if the expense falls through.'],
  ['budgets', 'Budgets', 'Planning', 'Set a spending limit for a category and period. Check the remaining amount against upcoming purchases. A budget tracks your limit. Use an account pocket if you also need to reserve cash.'],
  ['goals', 'Savings goals', 'Planning', 'Set a target for an emergency fund or equipment. Review progress against the target. Check Accounts separately to verify where the actual savings are held.'],
  ['categories', 'Categories', 'Review', 'Choose a month and compare the income and expense breakdowns. Search the chart lists for a category, then review the matching entries in Income or Expenses.'],
  ['reports', 'Reports', 'Review', 'Select the month you are closing. Check totals and payment methods against receipts, then export the monthly CSV. Keep exported files private.'],
  ['analytics', 'Analytics', 'Review', 'Choose a period and compare actual net income with the previous period. Review wallets and debt alongside net worth. Check the savings visibility setting before sharing an export.'],
  ['insights', 'Insights', 'Review', 'Check upcoming commitments and try a proposed purchase in the simulator. Choose the account you would use. Estimates depend on recorded entries and plans. Include any bills you have yet to enter in your decision.'],
  ['achievements', 'Achievements', 'Review', 'Review the milestones shown for your activity. Use the related budgets and savings goals to check the figures behind your progress.'],
  ['notifications', 'Notifications', 'Review', 'Open the bell to review alerts. Filter unread items and check the relevant budget or entry before marking an alert as read.'],
  ['settings', 'Settings and privacy', 'Account', 'Enable the pages you use in this browser. Review preferences and active sessions, revoke unfamiliar sessions and set a browser PIN if needed. Sign out when leaving a shared device.'],
  ['settings', 'Import, backup and sync', 'Account', 'Download a JSON backup before a restore. For CSV imports, preview the rows and review duplicates and errors before confirming. Check pending offline entries when you reconnect to avoid entering them twice.'],
  ['profile', 'Profile', 'Account', 'Review your details and available balance. Use the edit form to update your profile. Open Accounts to investigate any difference in cash.'],
  ['logout', 'Sign out', 'Account', 'Check for pending changes before leaving. Open Sign out and confirm to end this session.'],
].map(([path, title, group, body]) => ({ path, title, group, body }));

export default function Tutorial({ features }) {
  const [params] = useSearchParams();
  const topic = params.get('topic');
  const related = lessons.filter(item => item.path === topic);
  return <>
    <header className="ledger-heading">
      <div><h1>SpendSmart tutorial</h1><p>Follow a payment from receipt to month-end review.</p></div>
      {!!related.length && <Button component={Link} to="/dashboard/tutorial">All lessons</Button>}
    </header>
    {!related.length && <section className="ledger-panel tutorial-example">
      <h2>A week in a small business</h2>
      <p>Start with ₹10,000 in the bank. Record ₹5,000 from a client and ₹2,000 for supplies in that account. Reserve ₹3,000 in a pocket for rent.</p>
      <dl>
        <div><dt>Income less expenses</dt><dd>+₹3,000</dd></div>
        <div><dt>Bank balance</dt><dd>₹13,000</dd></div>
        <div><dt>Available to spend</dt><dd>₹10,000</dd></div>
      </dl>
      <p>The rent money stays in the bank until you pay it. This example adds nothing to your records.</p>
    </section>}
    <section className="ledger-panel">
      <h2>{related.length ? 'Help for this section' : 'Explore the workspace'}</h2>
      <RecordList key={topic} label="lessons" rows={related.length ? related : lessons}
        text={item => [item.title, item.body, item.group, item.path]} group={item => item.group}>
        {items => items.map(({ path, title, group, body }) => <article key={title} className="tutorial-lesson">
          <small>{group}</small><h3>{title}</h3><p>{body}</p>
          <Button component={Link} size="small" to={features[path] === false ? '/dashboard/settings' :
            path === 'overview' ? '/dashboard' : '/dashboard/' + path}>
            {features[path] === false ? 'Enable in Settings' : 'Open ' + (path === 'accounts' ? 'Accounts' : path === 'settings' ? 'Settings' : title)}
          </Button>
        </article>)}
      </RecordList>
    </section>
  </>;
}

Tutorial.propTypes = { features: PropTypes.object.isRequired };
