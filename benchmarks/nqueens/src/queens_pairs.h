// Constraint order from nqueensBenchmarkDDs, with the native adapter interface.
template <typename Adapter>
typename Adapter::dd_t original_queens(Adapter& adapter, int n)
{
  using DD = typename Adapter::dd_t;
  std::vector<DD> literals;
  std::vector<DD> negated;
  std::vector<DD> row_constraints;
  std::vector<DD> threats;
  const auto index = [n](int row, int col) { return row * n + col; };

  for (int i = 0; i < n * n; ++i) {
    literals.push_back(adapter.ithvar(i));
    negated.push_back(adapter.nithvar(i));
  }
  for (int row = 0; row < n; ++row) {
    auto clause = adapter.bot();
    for (int col = 0; col < n; ++col) clause |= literals[index(row, col)];
    row_constraints.push_back(std::move(clause));
  }
  for (int row = 0; row < n; ++row) {
    for (int col = 0; col < n; ++col) {
      const auto& target = literals[index(row, col)];
      const auto implication = [&](int r, int c) {
        return adapter.apply_imp(target, negated[index(r, c)]);
      };
      auto horizontal = adapter.top();
      auto vertical = adapter.top();
      auto rising = adapter.top();
      auto falling = adapter.top();
      for (int c = 0; c < n; ++c) if (c != col) horizontal &= implication(row, c);
      for (int r = 0; r < n; ++r) if (r != row) vertical &= implication(r, col);
      for (int r = 0; r < n; ++r) {
        const int c = r - row + col;
        if (r != row && c >= 0 && c < n) rising &= implication(r, c);
      }
      for (int r = 0; r < n; ++r) {
        const int c = row + col - r;
        if (r != row && c >= 0 && c < n) falling &= implication(r, c);
      }
      rising &= falling;
      vertical &= rising;
      horizontal &= vertical;
      threats.push_back(std::move(horizontal));
    }
  }

  auto result = adapter.top();
  for (auto& clause : row_constraints) {
    result &= clause;
    clause = adapter.bot();
  }
  for (auto& threat : threats) {
    result &= threat;
    threat = adapter.bot();
  }
  return result;
}
