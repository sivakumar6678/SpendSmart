import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import TrendingUpRounded from '@mui/icons-material/TrendingUpRounded';

export default function Brand({ to = '/', onClick }) {
  return <Link to={to} className="spend-brand" onClick={onClick}>
    <span className="spend-brand-mark"><TrendingUpRounded fontSize="small" /></span><span>SpendSmart</span>
  </Link>;
}
Brand.propTypes = { to: PropTypes.string, onClick: PropTypes.func };
