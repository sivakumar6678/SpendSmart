import PropTypes from 'prop-types';
import { Bar, Doughnut } from 'react-chartjs-2';
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, Tooltip } from 'chart.js';
import { money } from './ledger';
import { moneyValue } from './money';

ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip);

const colors = ['#9278B0', '#9B684B', '#79C9E2', '#D4D977', '#B9A0D6', '#ADB1A6', '#F2C94C', '#47768B'];
const commonOptions = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: { tooltip: { callbacks: { label: item => money.format(item.raw) } }, legend: { display: false } },
};

function CategoryChart({ title, rows, kind }) {
  const income = kind === 'income';
  const amounts = rows.map(row => moneyValue(row.amount));
  const swatches = rows.map((_, index) => colors[index % colors.length]);
  const chartData = {
    labels: rows.map(row => row.label),
    datasets: [{ data: amounts, backgroundColor: income ? colors[0] : swatches, borderRadius: income ? 4 : 0 }],
  };
  const hasData = amounts.some(amount => amount !== 0);
  return <section className="ledger-panel">
    <h2>{title}</h2>
    {hasData ? <>
      <div className="ledger-category-chart" style={income ? { height: Math.max(180, rows.length * 34) } : undefined}>
        {income
          ? <Bar aria-hidden="true" data={chartData} options={{ ...commonOptions, indexAxis: 'y', scales: {
            x: { beginAtZero: true, ticks: { callback: value => money.format(value) } },
            y: { grid: { display: false } },
          } }} />
          : <Doughnut aria-hidden="true" data={chartData} options={{ ...commonOptions, cutout: '66%' }} />}
      </div>
      <ul className="ledger-chart-values">
        {rows.map((row, index) => <li key={row.label}>
          <span><i aria-hidden="true" style={{ backgroundColor: income ? colors[0] : swatches[index] }} />{row.label}</span>
          <strong>{money.format(row.amount)}</strong>
        </li>)}
      </ul>
    </> : <p className="ledger-muted">{income ? 'No income in this period.' : 'No spending in this period.'}</p>}
  </section>;
}

const rowsType = PropTypes.arrayOf(PropTypes.shape({ label: PropTypes.string.isRequired, amount: PropTypes.oneOfType([PropTypes.number, PropTypes.string]).isRequired })).isRequired;
CategoryChart.propTypes = { title: PropTypes.string.isRequired, rows: rowsType, kind: PropTypes.oneOf(['income', 'expense']).isRequired };

export default function CategoryCharts({ incomeSources, categories }) {
  return <div className="ledger-columns">
    <CategoryChart title="Income by source" rows={incomeSources} kind="income" />
    <CategoryChart title="Spending by category" rows={categories} kind="expense" />
  </div>;
}
CategoryCharts.propTypes = { incomeSources: rowsType, categories: rowsType };
