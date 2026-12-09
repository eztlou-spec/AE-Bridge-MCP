using System;
using System.Collections.Concurrent;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Autodesk.Revit.UI;

namespace AEBridge.Revit
{
    /// <summary>
    /// Queues requests from the socket threads and runs them on Revit's main thread
    /// via ExternalEvent, which is the only supported way to call the Revit API from
    /// outside a command.
    /// </summary>
    internal class Dispatcher : IExternalEventHandler
    {
        private sealed class Job
        {
            public string Method = "";
            public JsonObject Params = new JsonObject();
            public readonly TaskCompletionSource<JsonNode?> Done =
                new TaskCompletionSource<JsonNode?>(TaskCreationOptions.RunContinuationsAsynchronously);
        }

        private readonly ConcurrentQueue<Job> _queue = new ConcurrentQueue<Job>();
        private readonly ExternalEvent _event;

        public Dispatcher()
        {
            // Must be created in a valid API context (OnStartup).
            _event = ExternalEvent.Create(this);
        }

        public Task<JsonNode?> Submit(string method, JsonObject parameters)
        {
            var job = new Job { Method = method, Params = parameters };
            _queue.Enqueue(job);
            var r = _event.Raise();
            if (r == ExternalEventRequest.Denied || r == ExternalEventRequest.TimedOut)
                Log.Info($"ExternalEvent.Raise returned {r}; job stays queued");
            return job.Done.Task;
        }

        public void Execute(UIApplication app)
        {
            while (_queue.TryDequeue(out var job))
            {
                try
                {
                    var result = Commands.Run(app, job.Method, job.Params);
                    job.Done.TrySetResult(result);
                }
                catch (Exception ex)
                {
                    job.Done.TrySetException(ex);
                }
            }
        }

        public string GetName() => "AE Bridge MCP dispatcher";
    }
}
