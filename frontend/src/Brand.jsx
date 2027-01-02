import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';

export default function Brand({ to = '/', onClick, compact = false }) {
  return <Link to={to} className={`spend-brand${compact ? ' spend-brand-compact' : ''}`} onClick={onClick}>
    <img className="spend-brand-icon" src="/spendsmart-logo.png" alt="" />
    <span>SpendSmart</span>
  </Link>;
}
Brand.propTypes = { to: PropTypes.string, onClick: PropTypes.func, compact: PropTypes.bool };
