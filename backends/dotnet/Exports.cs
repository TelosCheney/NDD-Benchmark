using System.Runtime.InteropServices;
using DecisionDiagrams;

public static class Exports
{
    private interface IManager
    {
        DD Constant(bool value);
        DD Variable(int index);
        DD Binary(int op, DD left, DD right);
        DD Not(DD value);
        DD Exists(DD value, int var);
        double Count(DD value);
        int Nodes(DD value);
        int Resident { get; }
        long Created { get; }
    }

    private sealed class Manager<T> : IManager where T : IDDNode, IEquatable<T>
    {
        private readonly DDManager<T> manager = new();
        private readonly VarBool<T>[] vars;
        private readonly VariableSet<T>[] singletons;

        public Manager(int count)
        {
            vars = Enumerable.Range(0, count).Select(_ => manager.CreateBool()).ToArray();
            singletons = new VariableSet<T>[count];
        }

        public DD Constant(bool value) => value ? manager.True() : manager.False();
        public DD Variable(int index) => manager.Id(vars[index]);
        public DD Binary(int op, DD left, DD right) =>
            op == 0 ? manager.And(left, right) : manager.Or(left, right);
        public DD Not(DD value) => manager.Not(value);
        public DD Exists(DD value, int var) =>
            manager.Exists(value, singletons[var] ??= manager.CreateVariableSet(vars[var]));
        public double Count(DD value) => manager.SatCount(value);
        public int Nodes(DD value) => manager.NodeCount(value);
        public int Resident => manager.NodeCount();
        public long Created => manager.NodesCreated;
    }

    private static IManager manager;
    private static DD Read(nint handle) => (DD)GCHandle.FromIntPtr(handle).Target;
    private static nint Hold(DD value) => GCHandle.ToIntPtr(GCHandle.Alloc(value));

    [UnmanagedCallersOnly]
    public static void Init(int variables, int complemented) =>
        manager = complemented != 0 ? new Manager<CBDDNode>(variables) : new Manager<BDDNode>(variables);

    [UnmanagedCallersOnly]
    public static nint Constant(int value) => Hold(manager.Constant(value != 0));
    [UnmanagedCallersOnly]
    public static nint Variable(int index) => Hold(manager.Variable(index));
    [UnmanagedCallersOnly]
    public static nint Copy(nint value) => Hold(Read(value));
    [UnmanagedCallersOnly]
    public static void Release(nint value) => GCHandle.FromIntPtr(value).Free();
    [UnmanagedCallersOnly]
    public static int Equal(nint a, nint b) => Read(a).Equals(Read(b)) ? 1 : 0;
    [UnmanagedCallersOnly]
    public static nint Binary(int op, nint a, nint b) => Hold(manager.Binary(op, Read(a), Read(b)));
    [UnmanagedCallersOnly]
    public static nint Not(nint a) => Hold(manager.Not(Read(a)));
    [UnmanagedCallersOnly]
    public static nint Exists(nint a, int var) => Hold(manager.Exists(Read(a), var));
    [UnmanagedCallersOnly]
    public static double Count(nint a) => manager.Count(Read(a));
    [UnmanagedCallersOnly]
    public static long Nodes(nint a) => manager.Nodes(Read(a));
    [UnmanagedCallersOnly]
    public static long Resident() => manager.Resident;
    [UnmanagedCallersOnly]
    public static long Created() => manager.Created;
}
